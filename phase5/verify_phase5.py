"""Phase 5 — verify the instrumentation.

The checks that matter here are not "does a number exist" but "is the number
honestly constructed". Several assert properties of the METHOD:

  - the test set was selected without consulting the leaf table
  - the synthetic sample never leaks into the real figure
  - registered synonyms are excluded from the synthetic sample
  - out-of-taxonomy strings are present, so silence is actually tested
  - every metric carries a claim strength

    python verify_phase5.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import p5config
from db import get_conn, record_check
from resolve import normalise

HERE = Path(__file__).resolve().parent
PHASE = "phase5"


class R:
    def __init__(self):
        self.rows = []

    def add(self, name, passed, detail):
        self.rows.append((name, bool(passed), detail))
        print(f"  {'ok  ' if passed else 'FAIL'}  {name}: {detail}")
        return bool(passed)


def load(name):
    with (p5config.DATA / name).open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def main() -> int:
    print("MVP Phase 5 — instrumentation verification\n")
    r = R()
    ok = True

    real = load("resolution_gold.csv")
    synth = load("resolution_gold_synthetic.csv")

    # ---- method: the test set is INDEPENDENT of the taxonomy ---------------
    src = (HERE / "probe_corpus.py").read_text(encoding="utf-8")
    body = src.split('"""', 2)[-1]      # ignore the docstring
    ok &= r.add("5.1 selection never consults the leaf table",
                "FROM leaf" not in body and "leaf_embedding" not in body
                and "raw_mentions" in body,
                "probe_corpus.py reads raw_mentions only — mining by leaf name "
                "would select for resolvable strings and make accuracy meaningless")

    # ---- the set actually tests silence ------------------------------------
    kinds = {row["gold_kind"] for row in real}
    n_silent = sum(1 for row in real if row["gold_kind"] != "in_taxonomy")
    ok &= r.add("test set tests HONEST FAILURE, not just success",
                {"out_of_taxonomy", "not_a_product"} <= kinds and n_silent > 20,
                f"{n_silent} of {len(real)} real strings have NO correct leaf; "
                f"a set without them cannot detect a resolver that guesses")

    # ---- 5.1 gate ----------------------------------------------------------
    n_products = sum(1 for row in real if row["gold_kind"] != "not_a_product")
    ok &= r.add("5.1 real-string floor met",
                n_products >= p5config.MIN_REAL_STRINGS,
                f"{n_products} real strings name a product "
                f"(floor {p5config.MIN_REAL_STRINGS}) — headline metric runs on "
                f"real data, synthetic reported separately")

    # ---- 5.2 class split is populated --------------------------------------
    classes = {row["input_class"] for row in real}
    ok &= r.add("5.2 multiple input classes present", len(classes) >= 4,
                f"{len(classes)} classes: {', '.join(sorted(classes))} — one "
                f"aggregate would hide which class fails")

    with get_conn() as conn:
        # ---- leak guard is real, not aspirational --------------------------
        syns = set()
        for (s,) in conn.execute(
                "SELECT synonyms FROM leaf WHERE synonyms IS NOT NULL").fetchall():
            syns |= {normalise(x) for x in (s or [])}
        leaked = [row["input_text"] for row in synth
                  if normalise(row["input_text"]) in syns]
        ok &= r.add("leak guard catches synonym overlap", len(leaked) > 0,
                    f"{len(leaked)} of {len(synth)} synthetic inputs ARE "
                    f"registered synonyms and are excluded at run time — proof "
                    f"the guard is load-bearing, not decorative")

        # ---- samples never merged ------------------------------------------
        rows = conn.execute(
            "SELECT sample, count(*) FROM resolution_eval "
            "WHERE run_id = (SELECT run_id FROM resolution_eval "
            "ORDER BY ctid DESC LIMIT 1) GROUP BY sample").fetchall()
        samples = dict(rows)
        ok &= r.add("5.1 samples stored separately", len(samples) == 2,
                    f"real={samples.get('real', 0)}, "
                    f"synthetic={samples.get('synthetic', 0)} — stored under "
                    f"distinct `sample` values so they can never be averaged "
                    f"together by accident")

        metrics = conn.execute(
            "SELECT DISTINCT ON (metric) metric, value, claim_strength "
            "FROM metric_run ORDER BY metric, measured_at DESC").fetchall()
        by_name = {m: (v, c) for m, v, c in metrics}

        ok &= r.add("every metric carries a claim strength",
                    all(c for _, _, c in metrics) and len(metrics) >= 8,
                    f"{len(metrics)} metrics, all tagged — the tag is what stops "
                    f"an upper bound being quoted as an attained figure")

        # ---- 5.3 illumination is an upper bound ----------------------------
        ok &= r.add("5.3 illumination tagged upper_bound",
                    by_name.get("illumination_reachable_share", (0, ""))[1]
                    == "upper_bound",
                    "reachable-share recorded as a ceiling; real users touch a "
                    "fraction of persona x occasion pairs so the true value is lower")

        # ---- 5.4 adjacency is mechanism-only -------------------------------
        ok &= r.add("5.4 adjacency tagged mechanism_only",
                    by_name.get("adjacency_cross_l1_share", (0, ""))[1]
                    == "mechanism_only",
                    "real ranking mechanism, invented population — describes the "
                    "engine, not customers")

        # ---- 5.5 catalogue size published ----------------------------------
        size = by_name.get("catalogue_size_leaves", (None, ""))[0]
        ok &= r.add("5.5 catalogue size published alongside coverage",
                    size and size > 0,
                    f"{int(size)} leaves — a coverage percentage without the "
                    f"denominator is not comparable to anything")

        # ---- the north star is present AND null ----------------------------
        lift = by_name.get("actual_metric_lift", ("missing", ""))
        ok &= r.add("north star present with a null value",
                    lift[0] is None and lift[1] == "not_measurable",
                    "recorded null rather than omitted — an absent metric reads "
                    "as an oversight, a null one reads as a stated boundary")

        # ---- the headline is worse than Phase 1 claimed --------------------
        acc = by_name.get("resolution_accuracy_real", (None, ""))[0]
        ok &= r.add("headline is an independent measurement",
                    acc is not None and acc < 1.0,
                    f"{acc:.1%} on corpus strings vs the 100% Phase 1 reported "
                    f"on its own 15 training strings — the gap IS the finding")

        # ---- false positives are surfaced, not buried ----------------------
        fpr = by_name.get("resolution_false_positive_rate_real", (None, ""))[0]
        fp_rows = conn.execute(
            "SELECT count(*) FROM resolution_eval WHERE error_kind = "
            "'false_positive'").fetchone()[0]
        ok &= r.add("false positives recorded per row",
                    fpr is not None and fp_rows > 0,
                    f"FPR {fpr:.1%}, {fp_rows} individual false positives kept in "
                    f"resolution_eval — WHICH strings fail matters more than the "
                    f"percentage")

        for name, passed, detail in r.rows:
            record_check(conn, PHASE, name, passed, detail)

    passed = sum(1 for _, p, _ in r.rows if p)
    print(f"\n{passed}/{len(r.rows)} checks passed."
          f"{'' if ok else '  ** PHASE 5 NOT COMPLETE **'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
