"""Phase 5.5 — the report.

Prints every metric grouped by CLAIM STRENGTH, strongest first, with the weak
tiers visually separated rather than listed alongside.

This ordering is the deliverable. A flat table of six numbers implies six
equally-supported findings, and only two of them are supported at all. The
grouping makes it impossible to quote the 18.3% illumination figure or the
89% adjacency figure as though they carried the same weight as the resolution
accuracy — which is the single most likely way this project could mislead
someone reading it quickly.

    python report.py
"""

from __future__ import annotations

import sys

import p5config
from db import get_conn

TIERS = [
    ("measured", "MEASURED — real inputs, real mechanism, hand-labelled truth",
     "Quote these."),
    ("measured_synth", "MEASURED ON SYNTHETIC INPUTS — mechanism real, inputs authored",
     "Quote with the word 'synthetic' attached, or not at all."),
    ("upper_bound", "UPPER BOUND — the true value is strictly LOWER",
     "Never quote as an attained figure."),
    ("mechanism_only", "MECHANISM ONLY — plumbing real, population invented",
     "Describes the engine, says nothing about customers."),
    ("not_measurable", "NOT MEASURABLE — out of scope without production access",
     "Present with a null value so its absence is a boundary, not an oversight."),
]


def main() -> int:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT ON (metric)
                   metric, value, unit, claim_strength, n, detail,
                   taxonomy_version, measured_at
            FROM metric_run
            ORDER BY metric, measured_at DESC
            """).fetchall()

    if not rows:
        print("No metrics recorded. Run measure_resolution.py, "
              "measure_coverage.py and measure_wired.py first.")
        return 1

    by_tier = {t: [] for t, _, _ in TIERS}
    for r in rows:
        by_tier.setdefault(r[3], []).append(r)

    print("=" * 74)
    print("MVP PHASE 5 — INSTRUMENTATION REPORT")
    print(f"taxonomy version {rows[0][6]}")
    print("=" * 74)

    for tier, heading, caution in TIERS:
        items = by_tier.get(tier) or []
        if not items:
            continue
        print(f"\n{heading}")
        print(f"  ({caution})")
        print("  " + "-" * 70)
        for metric, value, unit, _, n, detail, _, _ in sorted(items):
            if value is None:
                shown = "— (null by design)"
            elif unit == "fraction":
                shown = f"{value:.1%}"
            else:
                shown = f"{value:,.0f}"
            nn = f"n={n}" if n is not None else ""
            print(f"  {metric:<42} {shown:>10}  {nn}")
            for line in _wrap(detail, 66):
                print(f"      {line}")
        print()

    # The one number a reader should leave with.
    with get_conn() as conn:
        acc = conn.execute(
            "SELECT value FROM metric_run WHERE metric = "
            "'resolution_accuracy_real' ORDER BY measured_at DESC LIMIT 1"
        ).fetchone()
        fpr = conn.execute(
            "SELECT value FROM metric_run WHERE metric = "
            "'resolution_false_positive_rate_real' ORDER BY measured_at DESC "
            "LIMIT 1").fetchone()

    print("=" * 74)
    print("THE HEADLINE")
    print("=" * 74)
    if acc:
        print(f"  Leaf resolution on real corpus strings : {acc[0]:.1%}")
    if fpr:
        print(f"  False-positive rate                    : {fpr[0]:.1%}")
    print()
    print("  Phase 1 reported 100%. That figure was computed on the 15 strings")
    print("  the cascade was built from, so it measured memorisation. The")
    print("  number above is measured on strings selected from the corpus by")
    print("  purchase-context grammar, with no reference to the leaf table,")
    print("  and hand-labelled afterwards — including strings whose correct")
    print("  answer is 'no such category'.")
    print()
    print("  The false-positive rate is the number that matters for the")
    print("  product: it is how often the engine hands a user a category")
    print("  they never named.")
    return 0


def _wrap(text, width):
    words, line, out = text.split(), "", []
    for w in words:
        if len(line) + len(w) + 1 > width:
            out.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    if line:
        out.append(line)
    return out


if __name__ == "__main__":
    sys.exit(main())
