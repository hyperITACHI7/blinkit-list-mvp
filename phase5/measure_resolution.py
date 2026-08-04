"""Phase 5.2 — leaf-resolution accuracy, the headline measured metric.

This is the honest version of the "100%" figure from Phase 1. That figure was
computed on the 15 transliterated strings the cascade was BUILT from, so it
measured memorisation. This runs on strings mined from the corpus by
purchase-context grammar, with no reference to the leaf table (see
`probe_corpus.py`), hand-labelled afterwards.

WHAT COUNTS AS CORRECT
----------------------
    in_taxonomy       resolves to the gold leaf (or a listed alternate)
    out_of_taxonomy   resolves to NOTHING. Any leaf is a false positive
    not_a_product     resolves to NOTHING. Any leaf is a false positive

The second and third rows are the point. A resolver that always guesses scores
well on a test set built only of resolvable strings and catastrophically here.
`false_positive_rate` is therefore reported as prominently as accuracy — it is
the number that says whether the product invents categories for a user who
never named one.

TWO SAMPLES, REPORTED SEPARATELY (edgecaseMVP.md 5.1)
-----------------------------------------------------
    real       mined from the corpus. The strong claim
    synthetic  transliterations and deterministic typos. A WEAKER claim, and
               never merged into the real figure

The corpus contains no Hinglish product nouns at all — only Hinglish grammar
("kaise kare"). So the Hinglish class exists ONLY in the synthetic sample, and
the C4 claim can never be stronger than 'measured_synth' from this data.

TRAINING-DATA LEAK GUARD
------------------------
Any synthetic input already registered as a synonym is EXCLUDED and reported
as excluded. Testing tier 2 with tier 2's own contents is what produced the
misleading 100% in the first place; this makes that mistake structurally
impossible rather than a thing to remember.

    python measure_resolution.py
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict

import p5config
from db import get_conn
from resolve import resolve, normalise
import config


def load(path):
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def score(row, res):
    """Return (correct, error_kind)."""
    kind = row["gold_kind"]
    got = res.leaf_id
    if kind == "in_taxonomy":
        allowed = {int(row["gold_leaf_id"])}
        allowed |= {int(x) for x in (row.get("accept_also") or "").split("|") if x.strip()}
        if got in allowed:
            return True, "ok"
        return False, "missed" if got is None else "wrong_leaf"
    # out_of_taxonomy / not_a_product — the only correct answer is silence
    return (got is None), ("ok" if got is None else "false_positive")


def synonym_set(conn) -> set[str]:
    rows = conn.execute("SELECT synonyms FROM leaf WHERE synonyms IS NOT NULL").fetchall()
    out = set()
    for (syns,) in rows:
        for s in (syns or []):
            out.add(normalise(s))
    return out


def run_sample(conn, rows, sample, embedder, exclude: set[str] | None = None):
    results, excluded = [], []
    for row in rows:
        txt = row["input_text"]
        if exclude is not None and normalise(txt) in exclude:
            excluded.append(txt)
            continue
        res = resolve(conn, txt, embedder=embedder)
        ok, err = score(row, res)
        results.append((row, res, ok, err))
    return results, excluded


def report(title, results, note=""):
    n = len(results)
    if not n:
        print(f"\n{title}: no rows")
        return {}
    acc = sum(1 for _, _, ok, _ in results if ok) / n
    print(f"\n{title}  (n={n})")
    if note:
        print(f"  {note}")
    print(f"  overall accuracy      : {acc:.1%}")

    # 5.2 — split by input class. One aggregate hides which class fails.
    by_class = defaultdict(list)
    for row, res, ok, err in results:
        by_class[row["input_class"]].append(ok)
    print("  by input class (5.2):")
    for cls in sorted(by_class, key=lambda c: -len(by_class[c])):
        v = by_class[cls]
        print(f"    {cls:<10} {sum(v):>3}/{len(v):<3} {sum(v)/len(v):>6.1%}")

    by_kind = defaultdict(list)
    for row, res, ok, err in results:
        by_kind[row["gold_kind"]].append(ok)
    print("  by gold kind:")
    for k in ("in_taxonomy", "out_of_taxonomy", "not_a_product"):
        if k in by_kind:
            v = by_kind[k]
            print(f"    {k:<16} {sum(v):>3}/{len(v):<3} {sum(v)/len(v):>6.1%}")

    should_be_silent = [r for r in results if r[0]["gold_kind"] != "in_taxonomy"]
    fp = [r for r in should_be_silent if r[3] == "false_positive"]
    fpr = len(fp) / len(should_be_silent) if should_be_silent else 0.0
    print(f"  FALSE-POSITIVE RATE   : {fpr:.1%}  "
          f"({len(fp)} of {len(should_be_silent)} strings with no correct answer "
          f"were given a leaf anyway)")

    errs = defaultdict(list)
    for row, res, ok, err in results:
        if not ok:
            errs[err].append((row["input_text"], res.leaf_name, res.match_kind,
                              res.confidence))
    if errs:
        print("  failures:")
        for err in ("false_positive", "wrong_leaf", "missed"):
            for txt, name, mk, cf in errs.get(err, []):
                got = f"-> {name} [{mk} {cf:.2f}]" if name else "-> (nothing)"
                print(f"    {err:<15} {txt!r:<34} {got}")

    # which tier did the work
    tiers = defaultdict(int)
    for _, res, _, _ in results:
        tiers[res.match_kind] += 1
    print("  tier usage: " + ", ".join(f"{k}={v}" for k, v in
                                       sorted(tiers.items(), key=lambda x: -x[1])))
    return {"n": n, "accuracy": acc, "fpr": fpr}


def main() -> int:
    real_rows = load(p5config.DATA / "resolution_gold.csv")
    synth_rows = load(p5config.DATA / "resolution_gold_synthetic.csv")

    print("Phase 5.2 — leaf-resolution accuracy")
    print(f"  real sample      : {len(real_rows)} hand-labelled corpus strings")
    print(f"  synthetic sample : {len(synth_rows)} generated strings")

    from sentence_transformers import SentenceTransformer
    embedder = SentenceTransformer(config.EMBEDDING_MODEL)

    with get_conn() as conn:
        syns = synonym_set(conn)
        real, _ = run_sample(conn, real_rows, "real", embedder)
        synth, excluded = run_sample(conn, synth_rows, "synthetic", embedder,
                                     exclude=syns)

        # ---- 5.1 gate, decided from LABELS not regex -----------------------
        real_products = [r for r in real_rows if r["gold_kind"] != "not_a_product"]
        print(f"\n5.1 GATE (decided from labels)")
        print(f"  real strings that name a product : {len(real_products)}"
              f"  (floor {p5config.MIN_REAL_STRINGS})")
        if len(real_products) >= p5config.MIN_REAL_STRINGS:
            print(f"  VERDICT: REAL_ONLY for the headline metric. The synthetic")
            print(f"           sample is reported separately as a weaker claim,")
            print(f"           never merged in.")
        else:
            print(f"  VERDICT: SUPPLEMENT — headline metric must lean on the")
            print(f"           synthetic sample, and say so.")

        if excluded:
            print(f"\n  LEAK GUARD: {len(excluded)} synthetic inputs excluded — "
                  f"already registered synonyms, so resolving them would test\n"
                  f"              tier 2 against its own contents: {excluded}")

        r1 = report("REAL SAMPLE — corpus-mined, hand-labelled  [claim: measured]",
                    real,
                    "strings selected by purchase-context grammar with no "
                    "reference to the leaf table")
        r2 = report("SYNTHETIC SAMPLE — generated  [claim: measured_synth]",
                    synth,
                    "WEAKER CLAIM: inputs are authored, not observed. "
                    "Reported separately per 5.1 and never merged above.")

        # ---- persist -------------------------------------------------------
        run_id = f"r{int(__import__('time').time())}"
        for row, res, ok, err in real + synth:
            sample = "real" if row in real_rows else "synthetic"
            conn.execute(
                "INSERT INTO resolution_eval (run_id, input_text, sample, "
                "input_class, gold_kind, gold_leaf_id, got_leaf_id, "
                "got_match_kind, got_confidence, correct, error_kind) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                (run_id, row["input_text"], sample, row["input_class"],
                 row["gold_kind"],
                 int(row["gold_leaf_id"]) if row.get("gold_leaf_id") else None,
                 res.leaf_id, res.match_kind, res.confidence, ok, err))

        for metric, r, strength, detail in [
            ("resolution_accuracy_real", r1, "measured",
             "corpus-mined strings, hand-labelled, selection independent of the "
             "leaf table"),
            ("resolution_accuracy_synthetic", r2, "measured_synth",
             "authored transliterations and typos; registered synonyms excluded"),
        ]:
            if not r:
                continue
            conn.execute(
                "INSERT INTO metric_run (run_id, metric, value, unit, "
                "claim_strength, n, detail, taxonomy_version) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (run_id, metric) DO UPDATE SET value = EXCLUDED.value",
                (run_id, metric, r["accuracy"], "fraction", strength, r["n"],
                 detail, config.TAXONOMY_VERSION))
            conn.execute(
                "INSERT INTO metric_run (run_id, metric, value, unit, "
                "claim_strength, n, detail, taxonomy_version) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (run_id, metric) DO UPDATE SET value = EXCLUDED.value",
                (run_id, metric.replace("accuracy", "false_positive_rate"),
                 r["fpr"], "fraction", strength, r["n"],
                 "share of strings with no correct answer that were given a leaf",
                 config.TAXONOMY_VERSION))

    print(f"\nrun_id = {run_id}  (rows in resolution_eval, headline in metric_run)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
