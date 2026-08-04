"""Phase 3 — synthetic personas.

edgecaseMVP.md 6.5: hand-authored personas mean the demo is only ever tested
against flattering cases, and the "does removing the one convenient example
break it?" test fails. **At least one adversarial persona must ship as a
fixture.** Three do, and `verify_phase3.py` asserts the engine handles each
without crashing and without producing a bad suggestion.

All histories are SYNTHETIC. There is no live purchase data and the schema
records that fact — nothing here is presented as real behaviour.

    python personas.py            # seed
    python personas.py --show     # print what exists
"""

from __future__ import annotations

import argparse
import sys

import p3config  # noqa: F401  (sets sys.path)
from db import get_conn
from resolve import resolve

# (user_id, name, description, adversarial, history terms)
PERSONAS = [
    ("u_weekly", "Weekly grocery buyer",
     "Orders the same staples most weeks. The 81%-at-two-categories median.",
     False,
     ["toned milk", "whole wheat atta", "onion", "potato", "tomato",
      "basmati rice", "toor dal", "sunflower oil", "salt", "sugar"]),

    ("u_snacker", "Snacks-only buyer",
     "Buys snacks and nothing else — the single-aisle relationship the survey "
     "found in 19 of 21 respondents.",
     False,
     ["potato chips", "mixture namkeen", "milk chocolate", "cola",
      "instant noodles"]),

    ("u_broad", "Broad buyer",
     "Already crosses several parents. Tests that the breadth quota bites.",
     False,
     ["toned milk", "potato chips", "shampoo", "dishwash liquid", "paneer",
      "tea leaves", "curd", "bread", "eggs", "toothpaste", "onion", "tomato"]),

    # ---- adversarial fixtures (6.5) --------------------------------------
    ("u_empty", "Cold start — empty history",
     "ADVERSARIAL. No history at all. Novelty bonus is meaningless because "
     "every parent is untouched (3.10). Must not crash and must not rank "
     "arbitrarily.",
     True, []),

    ("u_sensitive", "All-sensitive basket",
     "ADVERSARIAL. History is entirely medicines and personal-health items. "
     "The engine must abstain silently — no suggestion, no explanation (7.2).",
     True,
     ["paracetamol", "ors sachets", "antacid", "condoms", "sanitary pads"]),

    ("u_oneleaf", "Single-leaf history",
     "ADVERSARIAL. Entire history is one leaf. Tests that a degenerate "
     "ownership set does not break parent detection.",
     True, ["toned milk"]),
]


def seed(conn, embedder) -> None:
    for user_id, name, desc, adv, terms in PERSONAS:
        conn.execute(
            """
            INSERT INTO persona (user_id, name, description, adversarial)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (user_id) DO UPDATE SET
                name = EXCLUDED.name,
                description = EXCLUDED.description,
                adversarial = EXCLUDED.adversarial
            """, (user_id, name, desc, adv))
        conn.execute("DELETE FROM persona_history WHERE user_id = %s", (user_id,))

        resolved = unresolved = 0
        for term in terms:
            res = resolve(conn, term, embedder=embedder)
            if not res.resolved:
                unresolved += 1
                continue
            conn.execute(
                "INSERT INTO persona_history (user_id, leaf_id) VALUES (%s, %s) "
                "ON CONFLICT DO NOTHING", (user_id, res.leaf_id))
            resolved += 1
        flag = " [ADVERSARIAL]" if adv else ""
        warn = f"  ({unresolved} unresolved)" if unresolved else ""
        print(f"  {user_id:<14}{resolved:>3} leaves{warn}{flag}")


def show(conn) -> None:
    for uid, name, adv, n in conn.execute(
            """
            SELECT p.user_id, p.name, p.adversarial, count(h.leaf_id)
            FROM persona p LEFT JOIN persona_history h USING (user_id)
            GROUP BY 1, 2, 3 ORDER BY p.adversarial, p.user_id
            """).fetchall():
        flag = " [ADVERSARIAL]" if adv else ""
        print(f"  {uid:<14}{n:>3} leaves  {name}{flag}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args()

    with get_conn() as conn:
        if args.show:
            show(conn)
            return 0
        from sentence_transformers import SentenceTransformer
        import config as p1config
        print("Phase 3 — seeding synthetic personas")
        seed(conn, SentenceTransformer(p1config.EMBEDDING_MODEL))
        n, adv = conn.execute(
            "SELECT count(*), count(*) FILTER (WHERE adversarial) FROM persona"
        ).fetchone()
        print(f"\n  {n} personas, {adv} adversarial (edgecaseMVP.md 6.5)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
