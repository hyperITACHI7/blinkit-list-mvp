"""Phase 3 — end-to-end demonstration.

Runs real inputs against real personas and prints what a surface would render.
Nothing is cherry-picked: every line comes from the engine, and the abstention
and unserved cases are shown alongside the happy path rather than hidden.

    python demo.py
"""

from __future__ import annotations

import sys

import p3config  # noqa: F401
from copy_layer import get_copy
from db import get_conn
from engine import assemble

SCENARIOS = [
    ("u_weekly",    "birthday party, ₹1500",  "the flagship demo input"),
    ("u_snacker",   "birthday party, ₹1500",  "same input, snacks-only history"),
    ("u_weekly",    "rajma",                  "a dish, no budget stated"),
    ("u_broad",     "weekly groceries, ₹800", "broad buyer — quota may bite"),
    ("u_empty",     "rajma",                  "ADVERSARIAL: cold start"),
    ("u_sensitive", "birthday party, ₹1500",  "ADVERSARIAL: sensitive basket"),
    ("u_weekly",    "someone unwell",         "sensitive occasion"),
    ("u_weekly",    "house party",            "below core-recall bar"),
    ("u_weekly",    "deep sea fishing trip",  "unresolvable"),
    ("u_weekly",    "party budget hmm",       "budget intent, unparseable"),
]


def rupees(paise: int | None) -> str:
    return "-" if paise is None else f"Rs {paise // 100}"


def main() -> int:
    from sentence_transformers import SentenceTransformer
    import config as p1config
    emb = SentenceTransformer(p1config.EMBEDDING_MODEL)

    with get_conn() as conn:
        for user_id, text, note in SCENARIOS:
            print("=" * 74)
            print(f"{user_id}  |  {text!r}")
            print(f"({note})")
            a = assemble(conn, user_id, text, emb, commit=False)

            print(f"  outcome : {a.outcome}")
            if a.message:
                print(f"  message : {a.message}")
            for n in a.notes:
                print(f"  note    : {n}")

            if a.items:
                have = [i for i in a.items if i.have]
                missing = [i for i in a.items if not i.have]
                print(f"  list    : {len(a.items)} items "
                      f"({len(have)} owned / {len(missing)} missing)")
                for i in a.items[:6]:
                    mark = "x" if i.have else " "
                    print(f"     [{mark}] {i.leaf_name:<24}{rupees(i.price_paise):>9}")
                if len(a.items) > 6:
                    print(f"         ... {len(a.items) - 6} more")
                if a.budget and a.budget.stated:
                    print(f"  budget  : {rupees(a.total_paise)} of "
                          f"{rupees(a.budget.paise)}  "
                          f"(headroom {rupees(a.headroom_paise)})")

            if a.suggestion:
                s = a.suggestion
                line = get_copy(conn, s.leaf_id, s.leaf_name, s.reason_code)
                tag = "NEW parent" if not s.same_l1 else "same parent"
                print(f"  SUGGEST : [ ] {s.leaf_name}  {rupees(s.price_paise)}  ({tag})")
                print(f'            "{line}"')
            else:
                print(f"  SUGGEST : none  ({a.suggestion_blocked})")
            print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
