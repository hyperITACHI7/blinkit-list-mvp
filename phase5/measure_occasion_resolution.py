"""Phase 5 — occasion-resolution accuracy (first measurement).

Mirrors measure_resolution.py for the occasion path. Gold phrases were authored
from common user language, NOT mined from the occasion table (see D11).

WHAT COUNTS AS CORRECT
----------------------
    in_taxonomy       resolves to the gold occasion phrase
    out_of_taxonomy   resolves to NOTHING — any match is a false positive

The out_of_taxonomy rows are the point. They include the three reproduced bug
cases (matar paneer, kadhai paneer, biryani rice) that the embedding tier was
silently substituting before D13 disabled it.

    python measure_occasion_resolution.py
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict

import p5config
from db import get_conn
from engine import resolve_occasion
import config


def load(path):
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def score(row, match):
    kind = row["gold_kind"]
    got = match.phrase if match else None
    if kind == "in_taxonomy":
        want = row["gold_occasion_phrase"]
        if got == want:
            return True, "ok"
        return False, "missed" if got is None else "wrong_occasion"
    return (got is None), ("ok" if got is None else "false_positive")


def report(title, results):
    n = len(results)
    if not n:
        print(f"\n{title}: no rows")
        return {}
    acc = sum(1 for _, _, ok, _ in results if ok) / n
    print(f"\n{title}  (n={n})")
    print(f"  overall accuracy      : {acc:.1%}")

    by_class = defaultdict(list)
    for row, _, ok, _ in results:
        by_class[row["input_class"]].append(ok)
    print("  by input class:")
    for cls in sorted(by_class, key=lambda c: -len(by_class[c])):
        v = by_class[cls]
        print(f"    {cls:<16} {sum(v):>3}/{len(v):<3} {sum(v)/len(v):>6.1%}")

    by_kind = defaultdict(list)
    for row, _, ok, _ in results:
        by_kind[row["gold_kind"]].append(ok)
    print("  by gold kind:")
    for k in ("in_taxonomy", "out_of_taxonomy"):
        if k in by_kind:
            v = by_kind[k]
            print(f"    {k:<16} {sum(v):>3}/{len(v):<3} {sum(v)/len(v):>6.1%}")

    should_be_silent = [r for r in results if r[0]["gold_kind"] != "in_taxonomy"]
    fp = [r for r in should_be_silent if r[3] == "false_positive"]
    fpr = len(fp) / len(should_be_silent) if should_be_silent else 0.0
    print(f"  FALSE-POSITIVE RATE   : {fpr:.1%}  "
          f"({len(fp)} of {len(should_be_silent)} strings with no correct "
          f"occasion were given one anyway)")

    errs = defaultdict(list)
    for row, match, ok, err in results:
        if not ok:
            got = (f"-> {match.canonical_name} [{match.match_kind} {match.confidence:.2f}]"
                   if match else "-> (nothing)")
            errs[err].append((row["input_text"], got))
    if errs:
        print("  failures:")
        for err in ("false_positive", "wrong_occasion", "missed"):
            for txt, got in errs.get(err, []):
                print(f"    {err:<15} {txt!r:<36} {got}")

    tiers = defaultdict(int)
    for _, match, _, _ in results:
        tiers[match.match_kind if match else "none"] += 1
    print("  tier usage: " + ", ".join(f"{k}={v}" for k, v in
                                       sorted(tiers.items(), key=lambda x: -x[1])))
    return {"n": n, "accuracy": acc, "fpr": fpr}


def main() -> int:
    rows = load(p5config.DATA / "occasion_gold.csv")
    print("Phase 5 — occasion-resolution accuracy")
    print(f"  gold sample : {len(rows)} hand-labelled user phrases")

    from sentence_transformers import SentenceTransformer
    embedder = SentenceTransformer(config.EMBEDDING_MODEL)

    results = []
    with get_conn() as conn:
        for row in rows:
            match = resolve_occasion(conn, row["input_text"], embedder)
            ok, err = score(row, match)
            results.append((row, match, ok, err))

        stats = report("OCCASION RESOLUTION  [claim: measured]", results)

        run_id = f"o{int(__import__('time').time())}"
        for row, match, ok, err in results:
            conn.execute(
                "INSERT INTO occasion_eval (run_id, input_text, input_class, "
                "gold_kind, gold_occasion_phrase, got_occasion_phrase, "
                "got_match_kind, got_confidence, correct, error_kind) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                (run_id, row["input_text"], row["input_class"], row["gold_kind"],
                 row.get("gold_occasion_phrase") or None,
                 match.phrase if match else None,
                 match.match_kind if match else "none",
                 match.confidence if match else 0.0,
                 ok, err))

        if stats:
            for metric, val in [("occasion_accuracy", stats["accuracy"]),
                                  ("occasion_false_positive_rate", stats["fpr"])]:
                conn.execute(
                    "INSERT INTO metric_run (run_id, metric, value, unit, "
                    "claim_strength, n, detail, taxonomy_version) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (run_id, metric) DO UPDATE SET value = EXCLUDED.value",
                    (run_id, metric, val, "fraction", "measured", stats["n"],
                     "user phrases hand-labelled, selection independent of "
                     "the occasion table",
                     config.TAXONOMY_VERSION))

    print(f"\nrun_id = {run_id}  (rows in occasion_eval, headline in metric_run)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
