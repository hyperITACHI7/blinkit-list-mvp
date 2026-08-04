"""Why did the event/situation occasions fail core-item recall?

Run after run_phase2.py. Prints the vote and gate picture per occasion kind so
the cause is visible rather than guessed at.
"""

from __future__ import annotations

import p2config  # noqa: F401  (sets sys.path)
from db import get_conn


def main() -> None:
    with get_conn() as conn:
        print("Votes by source and occasion kind")
        print(f"{'kind':<12}{'S1':>6}{'S2':>6}{'S3':>6}{'S4':>6}{'occ':>6}")
        for kind, s1, s2, s3, s4, n in conn.execute(
                """
                SELECT o.kind,
                       count(*) FILTER (WHERE v.source='S1_recipe'),
                       count(*) FILTER (WHERE v.source='S2_llm'),
                       count(*) FILTER (WHERE v.source='S3_embed'),
                       count(*) FILTER (WHERE v.source='S4_corpus'),
                       count(DISTINCT o.occasion_id)
                FROM occasion o
                LEFT JOIN occasion_source_vote v USING (occasion_id)
                GROUP BY o.kind ORDER BY o.kind
                """).fetchall():
            print(f"{kind:<12}{s1:>6}{s2:>6}{s3:>6}{s4:>6}{n:>6}")

        print("\nGate outcome by occasion kind")
        print(f"{'kind':<12}{'accept':>8}{'review':>8}{'reject':>8}")
        for kind, a, r, x in conn.execute(
                """
                SELECT o.kind,
                       count(*) FILTER (WHERE ol.status='auto_accept'),
                       count(*) FILTER (WHERE ol.status='review'),
                       count(*) FILTER (WHERE ol.status='rejected')
                FROM occasion o JOIN occasion_leaf ol USING (occasion_id)
                GROUP BY o.kind ORDER BY o.kind
                """).fetchall():
            print(f"{kind:<12}{a:>8}{r:>8}{x:>8}")

        print("\nOccasions with ZERO S2 votes (S2 was rate-limited mid-run)")
        for (name,) in conn.execute(
                """
                SELECT o.canonical_name FROM occasion o
                WHERE NOT EXISTS (SELECT 1 FROM occasion_source_vote v
                                  WHERE v.occasion_id=o.occasion_id
                                    AND v.source='S2_llm')
                ORDER BY o.occasion_id
                """).fetchall():
            print(f"   - {name}")

        print("\nCore items that were NOT accepted, for the worst occasions")
        for name, leaf, status, nsrc in conn.execute(
                """
                SELECT o.canonical_name, l.leaf_name,
                       coalesce(ol.status,'no votes'), coalesce(ol.n_effective,0)
                FROM occasion o
                JOIN occasion_core_item c USING (occasion_id)
                JOIN leaf l ON l.leaf_id = c.leaf_id
                LEFT JOIN occasion_leaf ol
                       ON ol.occasion_id=o.occasion_id AND ol.leaf_id=c.leaf_id
                WHERE o.kind <> 'dish'
                  AND (ol.status IS NULL OR ol.status <> 'auto_accept')
                ORDER BY o.canonical_name, l.leaf_name
                LIMIT 30
                """).fetchall():
            print(f"   {name:<20} {leaf:<22} {status:<12} n_eff={nsrc}")


if __name__ == "__main__":
    main()
