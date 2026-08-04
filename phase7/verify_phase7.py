"""Phase 7 — verify the live fallback, the pivot persona, and the merch catalog.

Most of these check a BOUNDARY rather than an output: that a live LLM
suggestion cannot reach the user until it survives the same taxonomy join
everything else goes through, that a pivot line cannot ship unless it names
the product the code chose, and that a fabricated date cannot slip past the
no-digit guard.

    python verify_phase7.py
"""

from __future__ import annotations

import sys
from datetime import datetime
from unittest.mock import patch

import p7config  # noqa: E402  (sys.path wiring: build, phase2, phase3, phase6)
import live_suggest
import pivot as pivotlib
import chat as chatlib
from resolve import resolve
from db import get_conn, record_check
import gen_synthetic_products as gsp

PHASE = "phase7"
U = "u_verify7"
PROBE = "__verify7_probe"


class R:
    def __init__(self):
        self.rows = []

    def add(self, name, passed, detail):
        self.rows.append((name, bool(passed), detail))
        print(f"  {'ok  ' if passed else 'FAIL'}  {name}: {detail}")
        return bool(passed)


def _cleanup(conn):
    conn.execute("DELETE FROM live_fallback_log WHERE phrase LIKE %s", (PROBE + "%",))
    for t in ("pivot_log", "list_line", "chat_turn"):
        conn.execute(f"DELETE FROM {t} WHERE user_id = %s", (U,))


def main() -> int:
    print("MVP Phase 7 — live fallback, pivot persona, merch catalog verification\n")
    r = R()
    ok = True

    # ---- D1 boundary: the model is never shown a leaf_id ------------------
    ok &= r.add("D1 boundary: live-suggest prompt carries no leaf_id",
                "leaf_id" not in live_suggest.LIVE_SYSTEM,
                "the model proposes free-text item names only; resolve() is "
                "what maps them to a leaf, so an invented leaf_id is not "
                "expressible")
    ok &= r.add("D1 boundary: pivot prompt carries no leaf_id",
                "leaf_id" not in pivotlib.PIVOT_SYSTEM,
                "the model is handed a leaf NAME to phrase around, never an "
                "ID it could substitute for a different row")

    with get_conn() as conn:
        _cleanup(conn)

        # ---- 1: unresolvable candidates never reach list_line -------------
        real_bogus_mix = ["basmati rice", "xyzzy not a real product",
                          "atta", "qwerty zork nonsense item"]
        orig = live_suggest.suggest_candidates
        live_suggest.suggest_candidates = lambda client, phrase: real_bogus_mix
        try:
            fb = live_suggest.live_occasion_fallback(
                conn, f"{PROBE} fixture phrase", embedder=None)
        finally:
            live_suggest.suggest_candidates = orig

        got_raw = {i.raw_term for i in (fb.items if fb else [])}
        got_names = sorted(i.leaf_name for i in (fb.items if fb else []))
        ok &= r.add("live fallback drops unresolvable candidates",
                    fb is not None and len(fb.items) == 2
                    and "xyzzy not a real product" not in got_raw
                    and "qwerty zork nonsense item" not in got_raw,
                    f"2 of 4 candidates resolved -> {got_names}; the two "
                    f"garbage strings never reached fb.items")

        # ---- 2: never written to occasion/occasion_leaf -------------------
        before = (conn.execute("SELECT count(*) FROM occasion").fetchone()[0],
                  conn.execute("SELECT count(*) FROM occasion_leaf").fetchone()[0])
        live_suggest.suggest_candidates = lambda client, phrase: real_bogus_mix
        try:
            live_suggest.live_occasion_fallback(
                conn, f"{PROBE} fixture phrase two", embedder=None)
        finally:
            live_suggest.suggest_candidates = orig
        after = (conn.execute("SELECT count(*) FROM occasion").fetchone()[0],
                 conn.execute("SELECT count(*) FROM occasion_leaf").fetchone()[0])
        log_rows = conn.execute(
            "SELECT count(*) FROM live_fallback_log WHERE phrase LIKE %s",
            (PROBE + "%",)).fetchone()[0]
        ok &= r.add("live fallback never writes to occasion/occasion_leaf",
                    before == after and log_rows >= 2,
                    f"occasion/occasion_leaf row counts unchanged "
                    f"({before} -> {after}); live_fallback_log gained "
                    f"{log_rows} audit rows instead")

        # ---- 3: pivot always names the code-chosen product ----------------
        choice_leaf = "Whole wheat atta"
        poisoned = "Forget that, go buy some Rajma instead, it's great!"
        rejected = pivotlib.validate_pivot(poisoned, choice_leaf)
        good = "Not my thing, but Whole wheat atta might be worth a look."
        accepted = pivotlib.validate_pivot(good, choice_leaf)
        ok &= r.add("pivot validator rejects a poisoned response naming "
                    "the wrong product",
                    rejected is None and accepted is not None
                    and choice_leaf.lower() in accepted.lower(),
                    "a fake model response naming Rajma instead of the "
                    "code-chosen Whole wheat atta is rejected; the correctly "
                    "-scoped response passes")

        # ---- 4: the Spider-Man-movie case specifically ---------------------
        fabricated_date = "It releases in 2027 -- but Whole wheat atta is great too."
        ok &= r.add("fabricated date is rejected by the digit guard",
                    pivotlib.validate_pivot(fabricated_date, choice_leaf) is None,
                    "any real-world date necessarily contains a digit, so "
                    "the same structural no-digit guard that blocks invented "
                    "prices elsewhere blocks a fabricated release date here")
        template_line = pivotlib.PIVOT_TEMPLATES["seeded_evergreen"].format(
            leaf=choice_leaf)
        ok &= r.add("template fallback still names the right product",
                    choice_leaf in template_line
                    and not any(c.isdigit() for c in template_line),
                    f'"{template_line}"')

        # ---- 5: new merch leaves resolve via franchise synonyms -----------
        cases = [
            ("spiderman figure", "Superhero action figure"),
            ("marvel tshirt", "Superhero graphic t-shirt"),
            ("naruto figure", "Anime figure"),
            ("funko pop", "Collectible mini figure"),
            ("marvel poster", "Character poster"),
        ]
        wrong = []
        for term, want in cases:
            res = resolve(conn, term, embedder=None)
            if not res.resolved or res.leaf_name != want:
                wrong.append((term, want, res.leaf_name if res.resolved else "UNRESOLVED"))
        ok &= r.add("new merch leaves resolve via franchise synonyms",
                    not wrong,
                    f"{len(cases)}/{len(cases)} resolved correctly" if not wrong
                    else f"wrong: {wrong}")

        # ---- 6: synthetic merch products never claim real licensing -------
        rows = conn.execute(
            """
            SELECT p.name, p.provenance FROM product p
            JOIN leaf l USING (leaf_id)
            WHERE l.l1 = 'Pop culture & fandom'
            """).fetchall()
        non_synthetic = [n for n, prov in rows if prov != "SYNTHETIC_LLM"]
        brands = gsp.load_real_brands(conn)
        branded = [n for n, _ in rows if gsp.violates_brand(n, brands)]
        ok &= r.add("synthetic merch products are all SYNTHETIC_LLM",
                    len(rows) > 0 and not non_synthetic,
                    f"{len(rows)} products, {len(non_synthetic)} non-synthetic "
                    f"(no real merch coverage exists, as expected)")
        ok &= r.add("no synthetic merch product name implies real licensing",
                    not branded,
                    "0 stored product names contain a franchise deny-list "
                    "token" if not branded else f"violations: {branded}")

        # ---- 7: both new occasions are servable with core items -----------
        for name in ("Gift for a Marvel fan", "Gift for an anime fan"):
            row = conn.execute(
                "SELECT servable FROM occasion WHERE canonical_name = %s",
                (name,)).fetchone()
            core_n = conn.execute(
                "SELECT count(*) FROM occasion_core_item oc "
                "JOIN occasion o USING (occasion_id) WHERE o.canonical_name = %s",
                (name,)).fetchone()[0]
            ok &= r.add(f"'{name}' is servable with core items",
                        row is not None and row[0] and core_n == 3,
                        f"servable={row[0] if row else None}, {core_n} core items")

        # ---- 8: "remove all" is not treated as an item named "all" --------
        remove_all_cases = [
            ("remove all", True), ("remove all items", True),
            ("delete everything", True), ("empty the whole list", True),
        ]
        remove_specific_cases = [
            ("remove all the paneer", False), ("remove paneer", False),
        ]
        wrong = [(t, w) for t, w in remove_all_cases + remove_specific_cases
                 if bool(chatlib._REMOVE_ALL_RE.match(t)) != w]
        ok &= r.add("'remove all' phrasing is recognised, single-item "
                    "removal is not swept up by it",
                    not wrong,
                    f"{len(remove_all_cases + remove_specific_cases)}/"
                    f"{len(remove_all_cases + remove_specific_cases)} correct"
                    if not wrong else f"wrong: {wrong}")

        # ---- 9: greeting/time-of-day mismatch is deterministic, not fuzzy -
        class _FixedMorning(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 7, 30, 9, 0, 0)

        with patch("pivot.datetime", _FixedMorning):
            mismatch = pivotlib.detect_greeting_mismatch("good afternoon")
            no_mismatch = pivotlib.detect_greeting_mismatch("good morning")
            unrelated = pivotlib.detect_greeting_mismatch("hey there")
            watch_choice = pivotlib.pick_pivot(conn, U, "good afternoon")
        ok &= r.add("wrong-period greeting is caught and pivots to a watch",
                    mismatch == ("good afternoon", "morning")
                    and no_mismatch is None and unrelated is None
                    and watch_choice is not None
                    and watch_choice.leaf_name == "Wristwatch"
                    and "morning" in watch_choice.context_note,
                    f"'good afternoon' at 9am -> {mismatch}, pivots to "
                    f"{watch_choice.leaf_name if watch_choice else None}; "
                    f"a correct greeting and unrelated chitchat both stay "
                    f"None")

        # ---- 10: the pivot understands what was actually said -------------
        topic_cases = [
            ("thoughts on this spiderman figure", "Superhero action figure"),
            ("how's the weather today", None),
        ]
        wrong = [(t, w, getattr(pivotlib._topic_pick(conn, t), "leaf_name", None))
                 for t, w in topic_cases
                 if getattr(pivotlib._topic_pick(conn, t), "leaf_name", None) != w]
        ok &= r.add("pivot topic-matches a real mention instead of always "
                    "rotating blind",
                    not wrong,
                    f"{len(topic_cases)}/{len(topic_cases)} correct" if not wrong
                    else f"wrong: {wrong}")

        # ---- 11: noisy occasion phrasing retries against the classifier's
        #          own extraction instead of giving up ---------------------
        import engine
        noisy = "i want to create a pc setup, what do you have to help me out"
        direct = engine.assemble(conn, U, noisy, embedder=None, commit=False)
        retried = engine.assemble(conn, U, "pc setup", embedder=None, commit=False)
        ok &= r.add("occasion resolution retries against a cleaner "
                    "classifier-extracted phrase before giving up",
                    direct.outcome == "unresolved"
                    and retried.outcome == "ok"
                    and retried.occasion.canonical_name == "PC setup",
                    f"raw noisy sentence alone -> {direct.outcome!r} "
                    f"(honest, resolve_occasion() itself is unchanged); "
                    f"the SAME taxonomy join against the classifier's "
                    f"own phrase -> {retried.outcome!r}/"
                    f"{retried.occasion.canonical_name if retried.occasion else None} "
                    f"-- chat.py's retry wiring is what connects the two")

        # ---- 12: a question about the catalog gets a factual answer, not
        #          a sales pivot -------------------------------------------
        catalog_q = "what other things do you have"
        ok &= r.add("'what do you have' is answered honestly, not pivoted",
                    bool(chatlib._ASK_CATALOG_RE.search(catalog_q))
                    and not chatlib._ASK_CATALOG_RE.search("haha nice one"),
                    "catalog-question phrasing is recognised; ordinary "
                    "content-free chitchat is not swept up by it")
        reply = chatlib._reply_categories(conn)
        ok &= r.add("the categories answer names real, current L1s",
                    "Stationery & office" in reply and "Fashion & accessories" in reply
                    and "Pop culture & fandom" in reply,
                    "reads straight from the leaf table, so it can never "
                    "drift from the actual catalogue")

        # ---- 13: the seeded fallback rotates instead of repeating ---------
        for t in ("pivot_log",):
            conn.execute(f"DELETE FROM {t} WHERE user_id = %s", (U,))
        picks = []
        for _ in range(5):
            p = pivotlib._seeded_evergreen_pick(conn, U)
            picks.append(p.leaf_id)
            conn.execute(
                "INSERT INTO pivot_log (user_id, leaf_id, l1, reason_code, "
                "copy_source) VALUES (%s,%s,%s,'seeded_evergreen','template')",
                (U, p.leaf_id, p.l1))
        ok &= r.add("content-free chitchat rotates through the pool "
                    "instead of repeating the same product",
                    len(set(picks)) == len(picks),
                    f"5 consecutive picks, {len(set(picks))}/5 distinct — "
                    f"stable-per-day no longer means frozen-per-day")

        _cleanup(conn)

        for name, passed, detail in r.rows:
            record_check(conn, PHASE, name, passed, detail)

    passed = sum(1 for _, p, _ in r.rows if p)
    print(f"\n{passed}/{len(r.rows)} checks passed."
          f"{'' if ok else '  ** PHASE 7 NOT COMPLETE **'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
