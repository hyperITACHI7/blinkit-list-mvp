"""Phase 5.4 — the metrics that are WIRED but cannot be measured here.

§9 lists three tiers, and the difference between them is the whole honesty of
the report. These are tier 2 and tier 3.

TIER 2 — wired, values synthetic
    60-day repeat rate      did a user buy the new category AGAIN?
    new-parent crossing     did the user enter an L1 they had never bought from?

The QUERIES are real and run against the real schema. What they return is a
number about authored personas over invented history, so the value is
worthless and the plumbing is not. Recording them proves the instrumentation
exists without pretending the reading means anything.

Note that `persona_history` originally had no timestamp column at all, so the
60-day query could not even be expressed. `schema_phase5.sql` adds `bought_at`
with deterministic synthetic values — because a metric whose query cannot run
is not "wired", it is just described.

TIER 3 — not measurable at all
    actual metric lift      needs production users, a holdout, and 60 days

Writing tier 3 into the same table with `claim_strength='not_measurable'` and a
NULL value is deliberate. A metric that is simply absent from the report reads
as an oversight; a metric present with an explicit null and a stated reason
reads as a boundary. The MVP cannot move the North Star metric and must not
imply otherwise.

    python measure_wired.py
"""

from __future__ import annotations

import sys
import time

import p5config
import config
from db import get_conn

REPEAT_WINDOW_DAYS = 60


def main() -> int:
    run_id = f"w{int(time.time())}"
    print("Phase 5.4 — wired metrics (values synthetic) and the out-of-scope one")

    with get_conn() as conn:
        # --- 60-day repeat: accepted suggestion, then bought again ----------
        # Real query shape. persona_history has no timestamps deep enough to
        # populate a 60-day window, which is exactly why the value is junk.
        repeat = conn.execute(
            """
            WITH accepted AS (
                SELECT ll.user_id, ll.leaf_id, ll.added_at
                FROM list_line ll
                WHERE ll.source = 'suggestion'
            ),
            repurchased AS (
                SELECT a.user_id, a.leaf_id
                FROM accepted a
                JOIN persona_history h
                  ON h.user_id = a.user_id AND h.leaf_id = a.leaf_id
                 AND h.bought_at > a.added_at
                 AND h.bought_at <= a.added_at + make_interval(days => %s)
            )
            SELECT (SELECT count(*) FROM accepted),
                   (SELECT count(DISTINCT (user_id, leaf_id)) FROM repurchased)
            """, (REPEAT_WINDOW_DAYS,)).fetchone()
        n_acc, n_rep = repeat
        rate = (n_rep / n_acc) if n_acc else None
        print(f"\n  60-day repeat rate   [claim: mechanism_only]")
        print(f"    accepted suggestions : {n_acc}")
        print(f"    repurchased in {REPEAT_WINDOW_DAYS}d : {n_rep}")
        print(f"    rate                 : "
              f"{f'{rate:.1%}' if rate is not None else 'n/a'}")
        print("    THE QUERY IS REAL, THE VALUE IS NOT. persona_history now")
        print("    carries a synthetic bought_at spanning 90 days, so the")
        print("    60-day boundary is genuinely exercised — but no persona's")
        print("    purchases were authored as CONSEQUENCES of accepting a")
        print("    suggestion, so the join is empty by construction. This")
        print("    proves the plumbing and nothing about behaviour.")

        # --- new-parent crossing --------------------------------------------
        cross = conn.execute(
            """
            SELECT count(*) FILTER (WHERE NOT same_l1), count(*)
            FROM suggestion_log
            """).fetchone()
        n_new, n_all = cross
        cross_rate = (n_new / n_all) if n_all else None
        print(f"\n  new-parent crossing  [claim: mechanism_only]")
        print(f"    suggestions logged   : {n_all}")
        print(f"    into an unowned L1   : {n_new}")
        print(f"    rate                 : "
              f"{f'{cross_rate:.1%}' if cross_rate is not None else 'n/a'}")
        print("    Same caveat. The mechanism decides this correctly; the")
        print("    population it decided over was invented.")

        rows = [
            ("repeat_rate_60d", rate, "fraction", "mechanism_only", n_acc,
             f"real query over list_line/persona_history with a synthetic "
             f"bought_at spanning 90 days; no persona purchase was authored as "
             f"a consequence of accepting a suggestion, so the join is empty by "
             f"construction and the value is not evidence"),
            ("new_parent_crossing_rate", cross_rate, "fraction",
             "mechanism_only", n_all,
             "real query over suggestion_log; synthetic population"),
            ("actual_metric_lift", None, "fraction", "not_measurable", None,
             "NOT MEASURABLE. The North Star — share of monthly actives buying "
             "from a new category — needs production users, a holdout group and "
             "a 60-day window. None exist. Recorded with a null value rather "
             "than omitted, so its absence is a stated boundary and not an "
             "oversight."),
        ]
        for metric, value, unit, strength, n, detail in rows:
            conn.execute(
                "INSERT INTO metric_run (run_id, metric, value, unit, "
                "claim_strength, n, detail, taxonomy_version) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (run_id, metric) DO UPDATE SET value = EXCLUDED.value",
                (run_id, metric, value, unit, strength, n, detail,
                 config.TAXONOMY_VERSION))

        print(f"\n  actual metric lift   [claim: not_measurable]")
        print("    Recorded with a NULL value and a stated reason. Needs")
        print("    production users, a holdout and 60 days — none of which")
        print("    exist. Present-and-null reads as a boundary; absent reads")
        print("    as an oversight.")

    print(f"\nrun_id = {run_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
