"""Phase 2 — verify the knowledge layer.

Asserts the edge-case corrections are actually live, not just written down,
and reports the numbers the architecture said to measure rather than assume
(§6.5: "log the actual auto-accept proportion from the first run and
recalibrate rather than trusting this estimate").

    python verify_phase2.py
"""

from __future__ import annotations

import sys

import p2config
from db import get_conn, record_check   # noqa: E402

PHASE = "phase2"


class R:
    def __init__(self):
        self.rows = []

    def add(self, name, passed, detail):
        self.rows.append((name, passed, detail))
        print(f"  {'ok  ' if passed else 'FAIL'}  {name}: {detail}")
        return passed


def main() -> int:
    print("MVP Phase 2 — knowledge layer verification\n")
    r = R()
    with get_conn() as conn:
        # --- structure ------------------------------------------------------
        occ, sens_occ = conn.execute(
            "SELECT count(*), count(*) FILTER (WHERE sensitive) FROM occasion"
        ).fetchone()
        ok = r.add("occasions", occ >= 25,
                   f"{occ} loaded, {sens_occ} sensitive")

        srcs = dict(conn.execute(
            "SELECT source, count(*) FROM occasion_source_vote GROUP BY 1"
        ).fetchall())
        ok &= r.add("sources", len(srcs) >= 3,
                    ", ".join(f"{k}={v}" for k, v in sorted(srcs.items())))

        pairs, acc, rev, rej = conn.execute(
            """
            SELECT count(*),
                   count(*) FILTER (WHERE status='auto_accept'),
                   count(*) FILTER (WHERE status='review'),
                   count(*) FILTER (WHERE status='rejected')
            FROM occasion_leaf
            """).fetchone()
        ok &= r.add("gate applied", pairs > 0,
                    f"{pairs} pairs: {acc} accept / {rev} review / {rej} reject")

        # --- C1: hallucination filtered structurally -------------------------
        kinds = dict(conn.execute(
            "SELECT match_kind, count(*) FROM occasion_source_vote GROUP BY 1"
        ).fetchall())
        ok &= r.add("C1 match_kind recorded", bool(kinds),
                    ", ".join(f"{k}={v}" for k, v in sorted(kinds.items())))

        # --- C2: correlated sources collapsed --------------------------------
        collapsed = conn.execute(
            "SELECT count(*) FROM occasion_leaf WHERE n_effective < n_sources"
        ).fetchone()[0]
        ok &= r.add("C2 independence enforced", collapsed > 0,
                    f"{collapsed} pairs had correlated sources collapsed "
                    f"(S3 + an embedding-resolved vote count as one)")

        # --- H18: sensitive leaves never accepted ----------------------------
        leaked = conn.execute(
            """
            SELECT count(*) FROM occasion_leaf ol JOIN leaf l USING (leaf_id)
            WHERE l.sensitive AND ol.status IN ('auto_accept','human_confirmed')
            """).fetchone()[0]
        ok &= r.add("sensitive leaves excluded", leaked == 0,
                    f"{leaked} sensitive leaves accepted (must be 0)")

        # --- 2.3: staple suppression -----------------------------------------
        ubiq = [row[0] for row in conn.execute(
            "SELECT leaf_name FROM leaf WHERE ubiquitous ORDER BY 1").fetchall()]
        ok &= r.add("staple suppression", len(ubiq) > 0,
                    f"{len(ubiq)} ubiquitous: {', '.join(ubiq)}")

        # --- 6.7: completeness gate ------------------------------------------
        servable, total = conn.execute(
            "SELECT count(*) FILTER (WHERE servable), count(*) FROM occasion"
        ).fetchone()
        ok &= r.add("servable occasions", servable >= 15,
                    f"{servable}/{total} pass the {p2config.CORE_RECALL_BAR:.0%} "
                    f"core-recall bar (§12 recommends >=15)")

        by_kind = conn.execute(
            """
            SELECT kind, count(*) FILTER (WHERE servable), count(*)
            FROM occasion GROUP BY kind ORDER BY kind
            """).fetchall()
        print("\n  Servable by kind:")
        for kind, s, t in by_kind:
            print(f"    {kind:<12} {s}/{t}")

        # --- the measured numbers §6.5 asked for -----------------------------
        auto_rate = acc / pairs if pairs else 0
        print(f"\n  Auto-accept rate: {auto_rate:.0%}  "
              f"(design assumed the review queue would be a MINORITY)")
        if auto_rate < 0.5:
            print("  ** The design assumption is falsified. §6.5 said to log this")
            print("     and recalibrate rather than trust the estimate. The queue")
            print("     is the majority, not the minority.")

        # A stricter bar was NOT applied to manufacture a pass — record the
        # thresholds actually in force so the result is reproducible.
        print(f"\n  Thresholds in force: AUTO_ACCEPT_SIM="
              f"{p2config.AUTO_ACCEPT_SIM}, CORE_RECALL_BAR="
              f"{p2config.CORE_RECALL_BAR}, UBIQUITY_CUTOFF="
              f"{p2config.UBIQUITY_CUTOFF}")

        for name, passed, detail in r.rows:
            record_check(conn, PHASE, name, passed, detail)

    passed = sum(1 for _, p, _ in r.rows if p)
    print(f"\n{passed}/{len(r.rows)} checks passed."
          f"{'' if ok else '  ** PHASE 2 NOT COMPLETE **'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
