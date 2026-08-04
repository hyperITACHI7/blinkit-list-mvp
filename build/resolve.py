"""Leaf resolution — the fallback cascade.

WHY THIS IS NOT EMBEDDING-FIRST
-------------------------------
phased_architectureMVP.md §7.1 proposed embedding cosine as the resolver, with
`kothmir / dhaniya / coriander` as the flagship example. Phase 0 measured it
(probe_hinglish.py, 2026-07-27):

    English<->English related   0.75    model works fine in its own language
    Hinglish<->English          0.22
    unrelated controls          0.17    the noise floor
    atta / wheat flour          0.06    below every control

Five of eight Hinglish pairs scored at or below the WORST unrelated control.
For transliterated Hindi the model has no usable signal, so embeddings cannot
be the primary path. edgecaseMVP.md C4 anticipated this; the measurement
confirmed it is worse than assumed.

THE CASCADE
-----------
Cheapest and most certain first; each tier records how it matched so Phase 5
can report accuracy split by path (edgecaseMVP.md 5.2 — a single aggregate
would hide exactly this failure).

    0  normalise      lowercase, strip, collapse space, fold transliterations
    0b generic guard  category-level words resolve to NOTHING
    1  exact leaf     normalised leaf_name                     conf 1.00
    2  synonym        normalised synonym  <- PRIMARY for Hinglish   conf 0.95
    3  trigram        pg_trgm similarity >= TRIGRAM_FLOOR      conf 0.55-0.90
    4  embedding      DISABLED — see ENABLE_EMBEDDING_TIER below
    5  unresolved     honest "I don't recognise that" — never a wrong guess

Tier 3 catches typos ("maggi noodel", "dishwash likuid"). Nothing rescues
`atta`/`wheat flour` — they share no characters and no vector neighbourhood.
Only the synonym table can, which is why it is tier 2.

WHAT PHASE 5 CHANGED
--------------------
Phase 1's self-authored test set reported 100% and showed the embedding tier
firing zero times, which read as "harmless insurance". Measured against 128
corpus strings it fires often and is wrong 7 times in 9 — it was the largest
single source of invented categories. It is now off, and a guard for
category-level words was added ahead of the whole cascade. Both decisions are
documented with their numbers directly below.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from db import get_conn

TRIGRAM_FLOOR = 0.42
EMBED_FLOOR = 0.55

# --- the embedding tier is OFF, on measured evidence -------------------------
# Phase 5 ran the cascade over 128 corpus strings selected without reference to
# the leaf table (phase5/measure_resolution.py). Precision by tier:
#
#     exact        5 / 5     100%
#     synonym      7 / 7     100%
#     trigram      7 / 14     50%
#     embedding    2 / 9      22%   <- this tier
#
# It is not a threshold problem. The two CORRECT embedding matches scored 0.69
# and 0.56; the seven wrong ones scored 0.73, 0.72, 0.61, 0.58, 0.56, 0.56 and
# 0.58. The wrong answers score HIGHER than the right ones, so the two
# distributions do not separate and no value of EMBED_FLOOR keeps the wins
# while dropping the losses. Raising the floor deletes correct matches first.
#
# What it was doing: mapping category words onto an arbitrary member.
# 'vegetables'->Spinach, 'fruits'->Banana, 'snacks'->Dark chocolate,
# 'grocery'->Sugar. That is the product asserting a category the user never
# named, which is the exact failure §3 ("deterministic decides, model assists")
# and C1 exist to prevent.
#
# Kept behind a flag rather than deleted so the decision stays visible and
# reversible: §7.1 called embeddings "the AI core", and the evidence that they
# are not is worth more than the removed lines.
ENABLE_EMBEDDING_TIER = False

# --- category-level terms resolve to NOTHING ---------------------------------
# These name an L1 or L2, not a leaf. "Give me snacks" does not identify a
# purchasable category, so the honest answer is that nothing was recognised —
# and a fuzzy tier left to itself will always find SOME leaf that shares
# characters or vector space with a category word.
#
# This is a taxonomy fact, not a stoplist hack: every term here sits at a level
# above `leaf`. `verify_phase1.py` asserts none of them is a real leaf name or
# synonym, so the guard can never silently shadow a genuine category.
GENERIC_TERMS = frozenset({
    "food", "foods", "food item", "food items", "food product", "food products",
    "grocery", "groceries", "grocery items", "fresh groceries",
    "online groceries", "provisions",
    "vegetable", "vegetables", "veggies", "sabzi", "fresh vegetables",
    "fruit", "fruits", "fresh fruit", "fresh fruits",
    "snack", "snacks",
    "item", "items", "product", "products", "stuff", "things",
    "essentials", "daily essentials", "household items",
})

# Deterministic transliteration folding. Indian users spell the same word
# many ways; these rules cost nothing and run before any model.
_TRANSLIT = [
    (r"ee", "i"), (r"oo", "u"), (r"aa", "a"),
    (r"ph", "f"), (r"kh", "k"), (r"gh", "g"), (r"th", "t"), (r"dh", "d"),
    (r"z", "j"), (r"v", "w"),
    (r"(.)\1+", r"\1"),          # collapse doubled letters
]


def normalise(text: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace."""
    t = (text or "").lower().strip()
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split())


def fold(text: str) -> str:
    """Aggressive transliteration fold, for the fuzzy tiers only.

    kothmir / kothmeer / kotmir  -> kotmir
    Never used for exact matching — it is lossy by design.
    """
    t = normalise(text)
    for pat, rep in _TRANSLIT:
        t = re.sub(pat, rep, t)
    return t


@dataclass
class Resolution:
    leaf_id: int | None
    leaf_name: str | None
    l1: str | None
    confidence: float
    match_kind: str          # exact | synonym | trigram | embedding | unresolved
    query: str

    @property
    def resolved(self) -> bool:
        return self.leaf_id is not None

    def __str__(self) -> str:
        if not self.resolved:
            return f"{self.query!r} -> UNRESOLVED"
        return (f"{self.query!r} -> {self.leaf_name} ({self.l1}) "
                f"[{self.match_kind} {self.confidence:.2f}]")


def _unresolved(q: str) -> Resolution:
    return Resolution(None, None, None, 0.0, "unresolved", q)


def resolve(conn, text: str, embedder=None) -> Resolution:
    """Resolve free text to a leaf, or honestly fail."""
    q = normalise(text)
    if not q:
        return _unresolved(text)

    # --- tier 0: category-level terms are not leaves ------------------------
    # Runs BEFORE everything, so no fuzzy tier downstream can override it.
    # Placing it after tier 1 would be pointless; placing it after tier 3 would
    # leave the exact failures it exists to stop.
    if q in GENERIC_TERMS:
        return _unresolved(text)

    # --- tier 1: exact leaf name -------------------------------------------
    row = conn.execute(
        """
        SELECT leaf_id, leaf_name, l1 FROM leaf
        WHERE lower(leaf_name) = %s LIMIT 1
        """, (q,)).fetchone()
    if row:
        return Resolution(row[0], row[1], row[2], 1.0, "exact", text)

    # --- tier 2: synonym (PRIMARY path for Indian-language terms) ----------
    row = conn.execute(
        """
        SELECT leaf_id, leaf_name, l1 FROM leaf
        WHERE EXISTS (SELECT 1 FROM unnest(synonyms) s WHERE lower(s) = %s)
        LIMIT 1
        """, (q,)).fetchone()
    if row:
        return Resolution(row[0], row[1], row[2], 0.95, "synonym", text)

    # --- tier 2b: synonym after transliteration folding --------------------
    folded = fold(text)
    row = conn.execute(
        """
        SELECT leaf_id, leaf_name, l1 FROM leaf, unnest(synonyms) s
        WHERE regexp_replace(
                regexp_replace(lower(s), '(ee|aa)', 'a', 'g'), '(oo)', 'u', 'g'
              ) = %s
        LIMIT 1
        """, (folded,)).fetchone()
    if row:
        return Resolution(row[0], row[1], row[2], 0.90, "synonym", text)

    # --- tier 3: trigram over names AND synonyms ---------------------------
    row = conn.execute(
        """
        WITH cand AS (
            SELECT leaf_id, leaf_name, l1,
                   similarity(lower(leaf_name), %(q)s) AS sim
            FROM leaf
            UNION ALL
            SELECT l.leaf_id, l.leaf_name, l.l1,
                   similarity(lower(s), %(q)s) AS sim
            FROM leaf l, unnest(l.synonyms) s
        )
        SELECT leaf_id, leaf_name, l1, max(sim) AS sim
        FROM cand GROUP BY 1, 2, 3
        HAVING max(sim) >= %(floor)s
        ORDER BY sim DESC LIMIT 1
        """, {"q": q, "floor": TRIGRAM_FLOOR}).fetchone()
    if row:
        sim = float(row[3])
        return Resolution(row[0], row[1], row[2],
                          round(min(0.90, 0.55 + sim * 0.4), 2), "trigram", text)

    # --- tier 4: embedding — DISABLED, see ENABLE_EMBEDDING_TIER -----------
    # `embedder` is still accepted so callers in phases 2-4 need no change, and
    # so re-enabling is a one-line edit rather than a re-wiring.
    if ENABLE_EMBEDDING_TIER and embedder is not None:
        vec = embedder.encode(q, normalize_embeddings=True)
        lit = "[" + ",".join(f"{x:.6f}" for x in vec.tolist()) + "]"
        row = conn.execute(
            """
            SELECT l.leaf_id, l.leaf_name, l.l1, 1 - (e.vec <=> %s::vector) AS cos
            FROM leaf_embedding e JOIN leaf l USING (leaf_id)
            ORDER BY e.vec <=> %s::vector LIMIT 1
            """, (lit, lit)).fetchone()
        if row and float(row[3]) >= EMBED_FLOOR:
            cos = float(row[3])
            return Resolution(row[0], row[1], row[2],
                              round(min(0.80, cos), 2), "embedding", text)

    return _unresolved(text)


if __name__ == "__main__":
    import sys
    with get_conn() as conn:
        for term in sys.argv[1:] or ["kothmir", "atta", "maggi noodel", "dish soap"]:
            print(resolve(conn, term))
