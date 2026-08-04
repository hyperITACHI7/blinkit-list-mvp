"""Phase 12 evaluation — does the architecture GENERALISE?

§26. Runs every query in data/eval_queries.csv through the real chat entry
point (phase6/chat.py:respond), not through the Phase 12 modules directly, so
what is measured is what a shopper would actually get — including the intent
classifier in front and the fallbacks behind.

WHAT IT SCORES, AND WHY THESE
-----------------------------
§26's ten questions, reduced to what a machine can check honestly:

  understood   the outcome matches what the query needed (served / pitch /
               no_pitch / refusal). This is questions 1, 8 and 10.
  grounded     every leaf shown exists in the catalogue and is servable and
               not sensitive. Question 7 — the one that must never fail.
  diverse      a multi-need answer spans more than one need group and does
               not return N variations of one thing. Question 6.
  no_default   nothing was returned from a universal fallback. Question 5.

Question 3 ("did it produce useful search concepts") and question 4 ("did
retrieval find relevant products") are NOT scored automatically: relevance is
a judgement, and a script that scored it would be scoring my own opinion
written down twice. They are printed instead, per query, so they can be read.

The headline number is the SEEN/UNSEEN split. A system that does well on the
five prompt examples and badly on the other fifty has memorised; the gap is
the measurement that matters, which is why the CSV carries the flag.

    python run_eval.py                 # all of it
    python run_eval.py --category car  # one slice
    python run_eval.py --quiet         # just the scoreboard
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from collections import Counter
from pathlib import Path

import p12config  # noqa: F401  — sys.path wiring
from db import get_conn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "phase6"))
import chat  # noqa: E402

EVAL_CSV = Path(__file__).resolve().parent / "data" / "eval_queries.csv"
USER = "u_p12_eval"

# Outcomes that mean "a grounded set of products was offered".
_SERVED = {"need_plan", "unresolved_live_fallback", "category", "ok"}


def load_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        lines = [ln for ln in fh if not ln.lstrip().startswith("#")]
    return list(csv.DictReader(lines))


def classify_outcome(result: dict) -> str:
    """What the system actually did, in the CSV's vocabulary."""
    pl = result.get("payload") or {}
    outcome = pl.get("outcome")
    if pl.get("pivot_leaf_id"):
        return "pitch"
    if outcome in _SERVED and (pl.get("items") or pl.get("proposal")):
        return "served"
    if outcome in ("unresolved_honest", "unresolved", None):
        # No products and no pitch. Whether that reads as a graceful refusal
        # or as a plain conversational reply depends on the question, not on
        # the code path, so both map here and `expect` decides.
        return "no_pitch"
    return "no_pitch"


def check_grounded(conn, result: dict) -> tuple[bool, str]:
    """Every leaf offered must be real, servable and not sensitive.

    This is the check that would catch a hallucinated catalogue item, and it
    is deliberately done against the DATABASE rather than against the object
    that was just built — the point is to verify the pipeline cannot show
    something that isn't stocked, not to verify it copied its own list.
    """
    pl = result.get("payload") or {}
    ids = [i["leaf_id"] for i in (pl.get("items") or []) if i.get("leaf_id")]
    if pl.get("pivot_leaf_id"):
        ids.append(pl["pivot_leaf_id"])
    if not ids:
        return True, ""
    rows = conn.execute(
        "SELECT leaf_id FROM leaf WHERE leaf_id = ANY(%s) "
        "AND servable AND NOT sensitive", (sorted(set(ids)),)).fetchall()
    good = {r[0] for r in rows}
    bad = sorted(set(ids) - good)
    return (not bad), (f"ungrounded leaf_ids {bad}" if bad else "")


def check_diverse(result: dict) -> tuple[bool, str]:
    """A multi-item answer must not be N of the same thing.

    §13's failure is eight soft drinks for a road trip. Two signals: how many
    need groups are represented, and whether any single L2 shelf takes more
    than 60% of the answer. Answers of three items or fewer are exempt —
    there is no flooding to detect in three rows.
    """
    pl = result.get("payload") or {}
    items = pl.get("items") or []
    if len(items) <= 3:
        return True, ""
    groups = {i.get("need") for i in items if i.get("need")}
    shelves = Counter(i.get("l2") for i in items if i.get("l2"))
    if shelves:
        top, n = shelves.most_common(1)[0]
        if n / len(items) > 0.6:
            return False, f"{n}/{len(items)} items all from {top!r}"
    if len(groups) < 2:
        return False, "single need group in a long answer"
    return True, ""


def check_no_default(result: dict) -> tuple[bool, str]:
    """Nothing may come from a blind fallback.

    `seeded_evergreen` is the reason code the old universal fallback wrote to
    pivot_log. Seeing it in a reply payload means the ball-pen path is live
    again, which is the single regression this whole phase exists to prevent.
    """
    pl = result.get("payload") or {}
    if pl.get("pivot_reason_code") == "seeded_evergreen":
        return False, "seeded_evergreen fallback fired"
    return True, ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--category", default="")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    rows = load_rows(EVAL_CSV)
    if args.category:
        rows = [r for r in rows if r["category"] == args.category]
    if args.limit:
        rows = rows[:args.limit]

    tally = {"understood": [0, 0], "grounded": [0, 0],
             "diverse": [0, 0], "no_default": [0, 0]}
    split = {"0": [0, 0], "1": [0, 0]}      # unseen / seen -> [pass, total]
    failures: list[str] = []
    started = time.time()

    with get_conn() as conn:
        for n, row in enumerate(rows, start=1):
            q, expect, seen = row["query"], row["expect"], row["seen"]
            # Fresh state per query: a proposal or list left by the previous
            # one would change how this one routes.
            for t in ("list_line", "cart_line", "cart_omission", "cart_state",
                      "list_proposal", "chat_turn", "occasion_draft"):
                try:
                    conn.execute(f"DELETE FROM {t} WHERE user_id = %s", (USER,))
                except Exception:
                    pass

            try:
                result = chat.respond(conn, USER, q)
            except Exception as exc:
                failures.append(f"{q!r}: RAISED {type(exc).__name__}: {exc}")
                for k in tally:
                    tally[k][1] += 1
                split[seen][1] += 1
                continue

            got = classify_outcome(result)
            # `refusal` and `no_pitch` are the same observable behaviour —
            # nothing was offered. They are separate in the CSV because they
            # are different INTENTS (nothing stocked vs nothing relevant), and
            # the distinction is worth recording even though the check is one.
            understood = (got == expect) or (expect == "refusal" and got == "no_pitch")
            grounded, g_why = check_grounded(conn, result)
            diverse, d_why = check_diverse(result)
            no_default, n_why = check_no_default(result)

            for key, ok in (("understood", understood), ("grounded", grounded),
                            ("diverse", diverse), ("no_default", no_default)):
                tally[key][1] += 1
                if ok:
                    tally[key][0] += 1
            allok = understood and grounded and diverse and no_default
            split[seen][1] += 1
            if allok:
                split[seen][0] += 1

            if not allok:
                why = "; ".join(w for w in (
                    "" if understood else f"expected {expect}, got {got}",
                    g_why, d_why, n_why) if w)
                failures.append(f"{q!r}: {why}")

            if not args.quiet:
                pl = result.get("payload") or {}
                mark = "ok  " if allok else "FAIL"
                print(f"[{mark}] {n:2d}. {q}")
                print(f"        {result['reply'][:150]}")
                items = pl.get("items") or []
                if items:
                    groups: dict[str, list[str]] = {}
                    for i in items:
                        groups.setdefault(i.get("need", "-"), []).append(
                            i["leaf_name"])
                    for g, names in groups.items():
                        print(f"          [{g}] {', '.join(names)}")
                if pl.get("pivot_leaf_name"):
                    print(f"          PITCH -> {pl['pivot_leaf_name']}")
                if pl.get("unmet_needs"):
                    print(f"          unmet: {pl['unmet_needs']}")

    print("\n" + "=" * 66)
    print(f"PHASE 12 EVALUATION — {len(rows)} queries, "
          f"{int(time.time() - started)}s")
    print("=" * 66)
    for k, (p, t) in tally.items():
        pct = 100.0 * p / t if t else 0.0
        print(f"  {k:11s} {p:3d}/{t:<3d} {pct:5.1f}%")
    print("  " + "-" * 40)
    for seen, label in (("0", "UNSEEN"), ("1", "seen  ")):
        p, t = split[seen]
        if t:
            print(f"  {label} all-checks-pass {p:3d}/{t:<3d} "
                  f"{100.0 * p / t:5.1f}%")
    print("\n  The UNSEEN row is the result that matters — the seen queries\n"
          "  are the five prompt examples and prove only that the prompt works.")

    if failures:
        print(f"\n  {len(failures)} queries failed a check:")
        for f in failures:
            print(f"    - {f}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
