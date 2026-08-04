"""Phase 5.3 — adjacency distribution and catalogue illumination.

Two metrics, and NEITHER is as strong as the resolution figure. Saying so is
the point of this file.

ADJACENCY (edgecaseMVP.md 5.4 — 'real mechanism, synthetic population')
-----------------------------------------------------------------------
The problem statement is about customers buying from a NEW category, so the
share of suggestions that cross an L1 boundary is the mechanism's own version
of the metric. The mechanism is real: gaps come from a set difference over
`occasion_leaf`, ranked by strength/novelty/cost, with the breadth quota and
the sensitive deny-list live.

The POPULATION is six authored personas. So this number describes what the
engine does, not what customers would do. Reported as `mechanism_only` —
it moves if the personas change, and no personas were sampled from anyone.

ILLUMINATION (edgecaseMVP.md 5.3 — 'this is an upper bound')
------------------------------------------------------------
"Share of the catalogue reachable by suggestion" counts leaves that COULD be
surfaced across every persona x occasion pair. Real users hit a fraction of
those pairs, so the true figure is strictly lower. Recorded as `upper_bound`
so it can never be quoted as attained coverage.

5.5 also requires the catalogue SIZE alongside any coverage percentage — a
share of 164 leaves and a share of a real quick-commerce catalogue are not
comparable quantities.

    python measure_coverage.py
"""

from __future__ import annotations

import sys
import time
from collections import Counter, defaultdict

import p5config
import config
from db import get_conn
import engine


def main() -> int:
    from sentence_transformers import SentenceTransformer
    embedder = SentenceTransformer(config.EMBEDDING_MODEL)
    run_id = f"c{int(time.time())}"

    with get_conn() as conn:
        personas = [r[0] for r in conn.execute(
            "SELECT user_id FROM persona ORDER BY user_id").fetchall()]
        occasions = [r[0] for r in conn.execute(
            "SELECT canonical_name FROM occasion WHERE servable "
            "ORDER BY canonical_name").fetchall()]
        n_leaves, = conn.execute("SELECT count(*) FROM leaf").fetchone()

        print("Phase 5.3 — adjacency and illumination")
        print(f"  population : {len(personas)} authored personas "
              f"x {len(occasions)} servable occasions = "
              f"{len(personas) * len(occasions)} pairs")
        print(f"  catalogue  : {n_leaves} leaves (5.5 — a coverage share is "
              f"meaningless without this)")

        # Sweep every pair WITHOUT committing, so measuring does not pollute
        # the very logs a later run reads (the breadth quota reads suggestion_log).
        cross, same = 0, 0
        reachable: set[int] = set()
        listed: set[int] = set()
        outcomes: Counter[str] = Counter()
        blocked: Counter[str] = Counter()
        by_l1: Counter[str] = Counter()

        for u in personas:
            for occ in occasions:
                a = engine.assemble(conn, u, f"{occ}, budget 2000",
                                    embedder=embedder, commit=False)
                outcomes[a.outcome] += 1
                for it in a.items:
                    listed.add(it.leaf_id)
                if a.suggestion:
                    s = a.suggestion
                    reachable.add(s.leaf_id)
                    by_l1[s.l1] += 1
                    if s.same_l1:
                        same += 1
                    else:
                        cross += 1
                elif a.suggestion_blocked:
                    blocked[a.suggestion_blocked] += 1

        total = cross + same
        print(f"\n  outcomes: " + ", ".join(f"{k}={v}" for k, v in outcomes.most_common()))
        if blocked:
            print(f"  suggestion blocked: " +
                  ", ".join(f"{k}={v}" for k, v in blocked.most_common()))

        print(f"\n  ADJACENCY  [claim: mechanism_only]  n={total} suggestions")
        if total:
            print(f"    cross-L1 (a NEW parent category) : {cross:>3}  "
                  f"{cross / total:.1%}")
            print(f"    same-L1  (deeper in a known one) : {same:>3}  "
                  f"{same / total:.1%}")
            print("    distinct L1s suggested into: " +
                  ", ".join(f"{k}({v})" for k, v in by_l1.most_common()))
        print(f"    POPULATION IS SYNTHETIC. {len(personas)} authored personas, not")
        print("    sampled users. This says what the engine does, not what")
        print("    customers do.")

        print(f"\n  ILLUMINATION  [claim: upper_bound]")
        print(f"    leaves reachable by suggestion : {len(reachable):>3} / "
              f"{n_leaves}  {len(reachable) / n_leaves:.1%}")
        print(f"    leaves appearing in any list   : {len(listed):>3} / "
              f"{n_leaves}  {len(listed) / n_leaves:.1%}")
        print("    UPPER BOUND. This is every leaf reachable across ALL persona")
        print("    x occasion pairs. A real user touches a few pairs, so their")
        print("    attained coverage is strictly lower — never quote this as")
        print("    'the product surfaces N% of the catalogue'.")

        for metric, value, strength, n, detail in [
            ("adjacency_cross_l1_share", (cross / total) if total else None,
             "mechanism_only", total,
             f"{len(personas)} authored personas x {len(occasions)} occasions; "
             f"real ranking mechanism, synthetic population (5.4)"),
            ("illumination_reachable_share", len(reachable) / n_leaves,
             "upper_bound", n_leaves,
             f"upper bound across all persona x occasion pairs (5.3); "
             f"catalogue size {n_leaves} leaves (5.5)"),
            ("catalogue_size_leaves", n_leaves, "measured", n_leaves,
             "5.5 — a coverage share is uninterpretable without the denominator"),
        ]:
            conn.execute(
                "INSERT INTO metric_run (run_id, metric, value, unit, "
                "claim_strength, n, detail, taxonomy_version) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (run_id, metric) DO UPDATE SET value = EXCLUDED.value",
                (run_id, metric, value,
                 "count" if metric.startswith("catalogue") else "fraction",
                 strength, n, detail, config.TAXONOMY_VERSION))

    print(f"\nrun_id = {run_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
