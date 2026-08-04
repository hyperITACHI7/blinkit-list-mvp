"""Phase 10 — resolve free text to a CATEGORY (L1 or L2), not a leaf.

build/resolve.py answers "which single product is this?". Nothing answered
"which shelf is this?", so typing a category name had nowhere to land: the
leaf resolver correctly refused it (D7 — category words are not leaves) and
the chat layer then treated the refusal as either an unrecognised item or as
chitchat. Neither is an answer to "show me what you have in X".

This is the same cascade shape as resolve(), one level up the tree, and it
reuses resolve()'s own normalise()/fold() rather than keeping a second copy
of the text-cleaning rules:

    exact (L1/L2 name) -> alias (category_alias) -> trigram

The trigram tier is what makes "kichin" work. That was never an LLM spelling
problem -- resolve() has had fuzzy matching since Phase 0 -- it was that
"kitchen" was not a target anywhere in the taxonomy to be fuzzy-matched
AGAINST. Naming the shelf is what fixes the typo.

D7 is not weakened by any of this. `snacks` and `groceries` still resolve to
NO LEAF; they now additionally resolve to a CATEGORY, which is exactly what
D7 said they were: "L1/L2-level words, not leaves".
"""

from __future__ import annotations

from dataclasses import dataclass, field

import p10config
from resolve import normalise, fold


@dataclass
class CategoryMatch:
    level: str                       # l1 | l2
    name: str
    match_kind: str                  # exact | alias | trigram
    confidence: float
    leaf_names: list[str] = field(default_factory=list)
    leaf_ids: list[int] = field(default_factory=list)
    parent_l1: str | None = None     # set for l2 matches

    @property
    def is_empty(self) -> bool:
        """A category can legitimately exist with nothing in it. That is a
        stock fact to report honestly, not a resolution failure."""
        return not self.leaf_ids


def _load_leaves(conn, level: str, name: str) -> tuple[list[int], list[str], str | None]:
    col = "l1" if level == "l1" else "l2"
    rows = conn.execute(
        f"SELECT leaf_id, leaf_name, l1 FROM leaf WHERE {col} = %s "
        f"AND servable AND NOT sensitive ORDER BY leaf_id", (name,)).fetchall()
    parent = rows[0][2] if (rows and level == "l2") else None
    return [r[0] for r in rows], [r[1] for r in rows], parent


def _match(conn, level: str, name: str, kind: str, conf: float) -> CategoryMatch:
    ids, names, parent = _load_leaves(conn, level, name)
    return CategoryMatch(level=level, name=name, match_kind=kind,
                         confidence=conf, leaf_ids=ids, leaf_names=names,
                         parent_l1=parent)


def resolve_category(conn, text: str) -> CategoryMatch | None:
    """Resolve free text to a category, or honestly return None.

    L2 is checked before L1 at every tier: "kitchen" should land on the
    specific shelf, not on the whole of Household essentials.
    """
    q = normalise(text)
    if not q:
        return None

    # --- tier 1: exact category name ---------------------------------------
    for level, col in (("l2", "l2"), ("l1", "l1")):
        row = conn.execute(
            f"SELECT DISTINCT {col} FROM leaf WHERE lower({col}) = %s LIMIT 1",
            (q,)).fetchone()
        if row:
            return _match(conn, level, row[0], "exact", 1.0)

    # --- tier 2: authored alias --------------------------------------------
    row = conn.execute(
        "SELECT level, cat_name FROM category_alias WHERE alias = %s LIMIT 1",
        (q,)).fetchone()
    if row:
        return _match(conn, row[0], row[1], "alias", 0.95)

    # --- tier 2b: alias after transliteration folding -----------------------
    # Same lossy fold resolve() uses for its own tier 2b, so "kapde"-style
    # spellings behave identically one level up.
    row = conn.execute(
        "SELECT level, cat_name FROM category_alias WHERE "
        "regexp_replace(regexp_replace(alias, '(ee|aa)', 'a', 'g'), "
        "'(oo)', 'u', 'g') = %s LIMIT 1", (fold(text),)).fetchone()
    if row:
        return _match(conn, row[0], row[1], "alias", 0.90)

    # --- tier 3: trigram over category names AND aliases --------------------
    # This is the tier that catches "kichin items" -> Kitchenware & crockery.
    row = conn.execute(
        """
        WITH cand AS (
            SELECT 'l2' AS level, l2 AS cat_name,
                   similarity(lower(l2), %(q)s) AS sim
            FROM leaf
            UNION ALL
            SELECT 'l1', l1, similarity(lower(l1), %(q)s) FROM leaf
            UNION ALL
            SELECT level, cat_name, similarity(alias, %(q)s)
            FROM category_alias
        )
        SELECT level, cat_name, max(sim) AS sim
        FROM cand GROUP BY 1, 2
        HAVING max(sim) >= %(floor)s
        ORDER BY sim DESC, cat_name LIMIT 1
        """,
        {"q": q, "floor": p10config.CATEGORY_TRIGRAM_FLOOR}).fetchone()
    if row:
        return _match(conn, row[0], row[1], "trigram",
                      round(min(0.90, 0.55 + float(row[2]) * 0.4), 2))

    return None


def nearest_categories(conn, text: str, limit: int = 2) -> list[str]:
    """'Closest shelf' names for an honest refusal, or [] if nothing is
    genuinely close.

    The floor is lower than resolve_category()'s — this is a hint, not an
    answer, and it is only reached after we have already said we don't stock
    the thing. But it is not ZERO: an unfloored ranking always returns its
    top row, so "power tools" came back as "the closest I have is Personal
    care", which reads as the assistant not understanding the question. No
    neighbour is a better answer than a nonsense one.
    """
    q = normalise(text)
    if not q:
        return []
    rows = conn.execute(
        """
        WITH cand AS (
            SELECT l1 AS cat_name, similarity(lower(l1), %(q)s) AS sim
            FROM leaf WHERE servable
            UNION ALL
            SELECT ca.cat_name, similarity(ca.alias, %(q)s)
            FROM category_alias ca
        )
        SELECT cat_name, max(sim) AS sim FROM cand
        GROUP BY 1 HAVING max(sim) >= %(floor)s
        ORDER BY sim DESC, cat_name LIMIT %(lim)s
        """, {"q": q, "lim": limit,
              "floor": p10config.NEAREST_CATEGORY_FLOOR}).fetchall()
    return [r[0] for r in rows]
