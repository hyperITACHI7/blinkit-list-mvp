"""Run the Phase 12 pipeline against ad-hoc queries and print every stage.

This is §27's observability requirement in its most direct form: one command
that shows query -> intent -> context -> need groups -> concepts -> retrieved
leaves with scores and the tier each came from.

    python demo.py "my phone keeps dying in the car"
    python demo.py            # a small default set
"""

from __future__ import annotations

import sys

import p12config  # noqa: F401  — sys.path wiring
import needs
import retrieve
from db import get_conn

DEFAULTS = [
    "I'm hosting a birthday party for 15 people tonight",
    "my phone keeps dying while I'm travelling",
    "I want to organize all the cables on my desk",
    "I'm studying but mosquitoes are killing me",
]


def show(conn, query: str, hint: str) -> None:
    print("=" * 72)
    print(f"QUERY   {query}")
    plan = needs.build_plan(query, catalogue_hint=hint)
    print(f"INTENT  {plan.intent_type}   relevance={plan.commerce_relevance}"
          f"   source={plan.source}  ({plan.ms} ms)")
    if plan.context:
        print(f"CONTEXT {plan.context}")
    for g in plan.need_groups:
        print(f"  NEED  [{g.priority:9s}] {g.need}")
        print(f"        concepts: {g.search_concepts}")

    r = retrieve.retrieve_for_plan(conn, plan)
    print("-" * 72)
    if r.is_empty:
        print("  RETRIEVED: nothing cleared the floor")
    for g in r.groups:
        print(f"  {g.need}  [{g.priority}]")
        for h in g.hits:
            print(f"      {h.score:.3f}  {h.tier:15s} {h.leaf_name}  "
                  f"({h.l1} > {h.l2})   <- {h.concept!r}")
    miss = [t["concept"] for t in r.trace if not t["n_kept"]]
    if miss:
        print(f"  no catalogue match for: {miss}")


if __name__ == "__main__":
    queries = sys.argv[1:] or DEFAULTS
    with get_conn() as conn:
        hint = retrieve.catalogue_hint(conn)
        for q in queries:
            show(conn, q, hint)
