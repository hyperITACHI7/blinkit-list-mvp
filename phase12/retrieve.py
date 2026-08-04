"""Phase 12 stage 2 — grounding concepts in the real catalogue.

This is the half of the pipeline with NO model in it. needs.py decides what
someone needs; this decides what we actually have, and it decides it in SQL.
The split matters: a concept like "mosquito repellent" is a hypothesis, and
this module is the only thing allowed to turn a hypothesis into something a
shopper sees (§20).

THE TIERS, AND WHY THEY ARE ORDERED THIS WAY
--------------------------------------------
    exact           the concept IS a leaf name                    1.00
    synonym         an AUTHORED synonym                           0.95
    enrich_alias    an INFERRED alias / generic type / term       0.80
    enrich_fts      English full-text over the enrichment doc     0.62
    enrich_trigram  character similarity over the same doc        0.50
    broadened       reached only by widening the query            0.35

The first two are the existing Phase 1 resolver, reused rather than
reimplemented — they are facts about the taxonomy and they outrank everything
below. The next three read leaf_enrichment, which is model-written, so they
score lower by construction: an inferred match can never beat an authored one
for the same leaf.

This is the hybrid §12 asks for, built from what Postgres already provides.
FTS handles "something to keep my phone alive while travelling" (stemming and
word overlap); trigram handles typos and transliterations that share
characters but no dictionary root. Neither needs new infrastructure, and
crucially neither needs the embedding model — see the note on §33 below.

ON §33 (EMBEDDING QUALITY)
--------------------------
The task asks whether the embedding model is adequate and says to change it
only with justification. It was measured twice in this project and disabled
both times: 22% precision on leaf resolution (D3) and again for occasions
(D13), with the WRONG matches scoring higher than the right ones, so no
threshold separates them. It is also the reason `sentence-transformers` and
`torch` are absent from requirements.txt — installing them costs ~90 MB of a
512 MB deployment (D19).

The failure it exhibited is exactly the one §5 warns about: mapping a word
onto an arbitrary member of a category. What was actually missing was not a
better vector space but a richer DOCUMENT to match against — before Phase 12
nothing indexed l2, and nothing indexed what a product is FOR. That is now
fixed in leaf_enrichment, and the lexical tiers read it. So the embedding tier
stays off, on evidence, and the deployment stays inside its memory budget.

WHAT THIS WILL NOT DO
---------------------
Return something rather than nothing. Every tier has a floor and the merged
score has KEEP_FLOOR beneath it; a query that matches nothing produces an
empty list, which callers must handle (§21). There is no default product.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import p12config
from resolve import resolve, normalise, fold

# Words to drop from the OR-fallback query specifically (§12/§20).
#
# Found by tracing a real failure: the concept "brain food" retrieved
# Aluminium foil, Chopping board and Serving bowls — none of them food, none
# of them relevant to concentration. `ts_rank_cd` does not apply a
# corpus-wide IDF, only a within-document weighting, so a single word that
# happens to appear in dozens of this catalogue's kitchen/grocery enrichment
# docs ("food", "home", "daily") scores exactly as high as a document that
# matches every word of the concept. In this 264-leaf catalogue "food" is
# functionally a stopword — it discriminates almost nothing — even though
# Postgres's 'english' config does not treat it as one.
#
# Same shape as build/resolve.py's GENERIC_TERMS: not a hack for one query,
# a fact about which words carry no signal in THIS corpus.
_OR_STOP = frozenset({
    "food", "foods", "home", "daily", "item", "items", "thing", "things",
    "stuff", "good", "something", "someone", "anything", "need", "needs",
    "want", "wants", "make", "makes", "keep", "keeps", "use", "using",
    "get", "gets", "kind", "kinds", "type", "types",
    # Packaging words that ride along on huge swathes of unrelated product
    # names (Cutlery SET, Building block SET, wristband/pin SET). Found the
    # same way as "food": "socket set" (a concept for "power tools", which
    # this catalogue does not stock at all) retrieved Cutlery set and
    # Building block set on "set" alone.
    "set", "sets", "kit", "kits", "pack", "packs", "combo", "combos",
    "pair", "pairs",
})

# Priority shades the final ranking so that, under RETRIEVE_TOTAL_CAP, an
# essential need keeps its slot against an optional one. Deliberately gentle:
# a weak essential match should still lose to a strong optional one, because
# the shopper notices a bad recommendation more than a missing nice-to-have.
PRIORITY_WEIGHT = {"essential": 1.00, "useful": 0.94, "optional": 0.88}


@dataclass
class Hit:
    leaf_id: int
    leaf_name: str
    l1: str
    l2: str
    score: float
    tier: str
    concept: str

    def as_dict(self) -> dict:
        return {"leaf_id": self.leaf_id, "leaf_name": self.leaf_name,
                "l1": self.l1, "l2": self.l2, "score": round(self.score, 3),
                "tier": self.tier, "concept": self.concept}


@dataclass
class GroupResult:
    need: str
    priority: str
    hits: list[Hit] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"need": self.need, "priority": self.priority,
                "hits": [h.as_dict() for h in self.hits]}


@dataclass
class Retrieval:
    groups: list[GroupResult] = field(default_factory=list)
    trace: list[dict] = field(default_factory=list)

    @property
    def leaf_ids(self) -> list[int]:
        return [h.leaf_id for g in self.groups for h in g.hits]

    @property
    def is_empty(self) -> bool:
        return not any(g.hits for g in self.groups)

    def as_dict(self) -> dict:
        return {"groups": [g.as_dict() for g in self.groups],
                "trace": self.trace}


def _score(tier: str, quality: float) -> float:
    """Tier sets the band; quality decides where in it — and whether the hit
    clears KEEP_FLOOR at all.

    quality is 0..1. QUALITY_FLOOR controls how much a tier guarantees: the
    higher it is, the more a weak match in a strong tier beats a strong match
    in a weak one. It is deliberately low enough (0.55) that the bands straddle
    KEEP_FLOOR, because a floor that only reorders results cannot drop a bad
    one — and dropping bad ones is the whole job of §21 and §31.
    """
    q = max(0.0, min(1.0, quality))
    qf = p12config.QUALITY_FLOOR
    return p12config.TIER_WEIGHTS.get(tier, 0.3) * (qf + (1.0 - qf) * q)


def catalogue_hint(conn, limit: int = 20) -> str:
    """The compact taxonomy context §10/§23 ask for — L1 names only.

    Read from the catalogue rather than hardcoded, so a taxonomy change
    updates the prompt automatically. L1 only, because the full L2 list is
    ~90 names and §23 is explicit that the runtime prompt stays small.
    """
    rows = conn.execute(
        "SELECT l1, count(*) AS n FROM leaf WHERE servable AND NOT sensitive "
        "GROUP BY l1 ORDER BY n DESC LIMIT %s", (limit,)).fetchall()
    return ", ".join(r[0].lower() for r in rows)


# ---------------------------------------------------------------------------
# the tiers
# ---------------------------------------------------------------------------

def _tier_taxonomy(conn, concept: str) -> list[tuple[int, str, float]]:
    """Tiers 1-2: the existing Phase 1 resolver.

    Only exact and synonym are accepted. A trigram rescue is deliberately NOT
    taken here for the same reason phase7/live_suggest.py refuses it: the
    input is a term a MODEL invented, not one a shopper typed, so a fuzzy
    near-miss is far more likely to be an invention than a typo. Trigram is
    still available below, but against the enrichment document, where a match
    means something broader than "these two strings look alike".

    `resolve()` itself does NOT filter `sensitive` — correct for its normal
    callers (chat.py's add_items), where a shopper who TYPED "bandages"
    exactly meant to. This module is not that: every concept here was
    PROPOSED by the model on the shopper's behalf, the same relationship
    phase7/live_suggest.py and pivot.py's `_catalog_gap_pick` have to their
    inputs, and both of those filter sensitive explicitly. Traced live:
    "Going trekking this weekend" surfaced Bandages via an exact synonym
    match on a "first aid" concept the model proposed — never typed, never
    asked for, and exactly the leak `sensitive` exists to prevent.
    """
    res = resolve(conn, concept)
    if not (res.resolved and res.match_kind in ("exact", "synonym")):
        return []
    row = conn.execute(
        "SELECT servable, sensitive FROM leaf WHERE leaf_id = %s",
        (res.leaf_id,)).fetchone()
    if not row or not row[0] or row[1]:
        return []
    return [(res.leaf_id, res.match_kind, 1.0)]


def _tier_enrich_alias(conn, concept: str) -> list[tuple[int, str, float]]:
    """Exact hit on an inferred alias, generic type, or search term."""
    q = normalise(concept)
    if not q:
        return []
    rows = conn.execute(
        """
        SELECT e.leaf_id
        FROM leaf_enrichment e JOIN leaf l USING (leaf_id)
        WHERE l.servable AND NOT l.sensitive
          AND (lower(e.generic_type) = %(q)s
               OR %(q)s = ANY (SELECT lower(x) FROM unnest(e.aliases) x)
               OR %(q)s = ANY (SELECT lower(x) FROM unnest(e.search_terms) x))
        LIMIT %(lim)s
        """, {"q": q, "lim": p12config.RETRIEVE_PER_CONCEPT}).fetchall()
    return [(r[0], "enrich_alias", 1.0) for r in rows]


_FTS_SQL = """
    SELECT e.leaf_id, ts_rank_cd(e.search_tsv, qy) AS rank
    FROM leaf_enrichment e
    JOIN leaf l USING (leaf_id),
         {qfn}('english', %(q)s) AS qy
    WHERE l.servable AND NOT l.sensitive
      AND e.search_tsv @@ qy
      AND ts_rank_cd(e.search_tsv, qy) >= %(floor)s
    ORDER BY rank DESC
    LIMIT %(lim)s
"""


def _tier_enrich_fts(conn, concept: str) -> list[tuple[int, str, float]]:
    """English full-text over the flattened enrichment document.

    TWO PASSES, and the second one matters more than it looks.

    Pass 1 is `websearch_to_tsquery`, which ANDs the terms. That is right for
    a need-engine concept, which is a short noun phrase ("mosquito repellent")
    where every word should be present.

    Pass 2 ORs them, and only runs when the AND found nothing. Without it, any
    input longer than a few words retrieves NOTHING at all — "something to
    keep my phone alive while travelling" requires the tokens `someth & keep &
    phone & aliv & travel` to co-occur in one document, and no product
    document contains "something". That is not a hypothetical input: it is
    exactly what `needs.deterministic_plan()` produces when Groq is
    unavailable, which passes the whole message through as one concept. With
    AND only, a Groq outage meant retrieval returned nothing rather than
    degrading.

    The OR pass is safe because it is scored, not just filtered: ts_rank_cd
    falls with the proportion of the query matched, so a document sharing one
    common word lands below KEEP_FLOOR and is dropped. Partial overlap has to
    be substantial to survive.
    """
    q = normalise(concept)
    if not q:
        return []
    params = {"q": q, "floor": p12config.FTS_FLOOR,
              "lim": p12config.RETRIEVE_PER_CONCEPT}
    rows = conn.execute(
        _FTS_SQL.format(qfn="websearch_to_tsquery"), params).fetchall()

    if not rows:
        # Build the OR query from words only. normalise() has already reduced
        # the string to word characters and spaces; this filters to plain
        # alphanumerics so nothing can reach to_tsquery as an operator, and
        # _OR_STOP drops the words that carry no signal in THIS catalogue.
        words = [w for w in q.split()
                 if w.isalnum() and len(w) > 2 and w not in _OR_STOP]
        if len(words) > 1:
            rows = conn.execute(
                _FTS_SQL.format(qfn="to_tsquery"),
                {**params, "q": " | ".join(words)}).fetchall()

    # ts_rank_cd is unbounded; 0.25 is a generous ceiling for a short concept
    # against a short document, so most real matches land near the top of the
    # tier's band and the ordering inside it is still meaningful.
    return [(r[0], "enrich_fts", min(1.0, float(r[1]) / 0.25)) for r in rows]


def _tier_enrich_trigram(conn, concept: str) -> list[tuple[int, str, float]]:
    """Character similarity — the typo and transliteration net.

    Matched against generic_type rather than the whole document: similarity()
    over a long document is dominated by length, and every leaf would score a
    little. The generic type is the one short field that names the thing.
    """
    q = normalise(concept)
    if not q:
        return []
    rows = conn.execute(
        """
        SELECT e.leaf_id,
               greatest(similarity(e.generic_type, %(q)s),
                        similarity(e.generic_type, %(f)s)) AS sim
        FROM leaf_enrichment e JOIN leaf l USING (leaf_id)
        WHERE l.servable AND NOT l.sensitive
          AND greatest(similarity(e.generic_type, %(q)s),
                       similarity(e.generic_type, %(f)s)) >= %(floor)s
        ORDER BY sim DESC
        LIMIT %(lim)s
        """, {"q": q, "f": fold(concept),
              "floor": p12config.ENRICH_TRIGRAM_FLOOR,
              "lim": p12config.RETRIEVE_PER_CONCEPT}).fetchall()
    return [(r[0], "enrich_trigram", float(r[1])) for r in rows]


def _tier_broadened(conn, concept: str) -> list[tuple[int, str, float]]:
    """§31 — controlled widening, reached only when everything above found
    nothing for this concept.

    Two steps, and it stops:

      1. the NEED behind the concept — match it against functional_needs and
         problems_solved specifically. "spider man action figure" fails every
         tier above if we stock no Spider-Man item, but "action figure" is a
         generic type we do have.
      2. the head noun alone — the last word of a multi-word concept, which
         is the noun in English noun phrases ("superhero action FIGURE").

    What it deliberately does NOT do is climb to the parent category and take
    whatever is there. §31 is explicit that broadening to "stationery" for a
    Spider-Man query is unacceptable, and a parent-category step is exactly
    how that happens: every leaf has an L1, so an L1 step always returns
    something. The floor does the rest — broadened scores sit near KEEP_FLOOR,
    so a weak widening is dropped rather than shown.
    """
    q = normalise(concept)
    if not q:
        return []

    rows = conn.execute(
        """
        SELECT e.leaf_id, max(sim) AS sim FROM (
            SELECT e.leaf_id,
                   greatest(similarity(x, %(q)s), similarity(e.generic_type, %(q)s)) AS sim
            FROM leaf_enrichment e, unnest(e.functional_needs || e.problems_solved) x
        ) e
        JOIN leaf l USING (leaf_id)
        WHERE l.servable AND NOT l.sensitive AND sim >= %(floor)s
        GROUP BY e.leaf_id ORDER BY sim DESC LIMIT %(lim)s
        """, {"q": q, "floor": p12config.ENRICH_TRIGRAM_FLOOR,
              "lim": p12config.RETRIEVE_PER_CONCEPT}).fetchall()
    if rows:
        return [(r[0], "broadened", float(r[1])) for r in rows]

    head = q.split()[-1] if len(q.split()) > 1 else ""
    if len(head) < 4:
        return []
    rows = conn.execute(
        """
        SELECT e.leaf_id, similarity(e.generic_type, %(h)s) AS sim
        FROM leaf_enrichment e JOIN leaf l USING (leaf_id)
        WHERE l.servable AND NOT l.sensitive
          AND similarity(e.generic_type, %(h)s) >= %(floor)s
        ORDER BY sim DESC LIMIT %(lim)s
        """, {"h": head, "floor": p12config.ENRICH_TRIGRAM_FLOOR,
              "lim": p12config.RETRIEVE_PER_CONCEPT}).fetchall()
    return [(r[0], "broadened", float(r[1])) for r in rows]


# ---------------------------------------------------------------------------
# per-concept search
# ---------------------------------------------------------------------------

_TIERS = (_tier_taxonomy, _tier_enrich_alias, _tier_enrich_fts,
          _tier_enrich_trigram)


def search_concept(conn, concept: str, allow_broadening: bool = True
                   ) -> tuple[list[Hit], dict]:
    """One concept -> scored leaves, plus a trace row for §27.

    Every tier runs (they are cheap indexed lookups), and a leaf keeps its
    BEST tier. Running them all rather than stopping at the first hit matters
    for ordering: a leaf found by both `synonym` and `enrich_fts` should be
    scored as a synonym match, and short-circuiting would make that depend on
    tier order rather than on match quality.
    """
    raw: dict[int, tuple[str, float]] = {}
    for tier_fn in _TIERS:
        for leaf_id, tier, quality in tier_fn(conn, concept):
            s = _score(tier, quality)
            if leaf_id not in raw or s > raw[leaf_id][1]:
                raw[leaf_id] = (tier, s)

    broadened = False
    if not raw and allow_broadening:
        broadened = True
        for leaf_id, tier, quality in _tier_broadened(conn, concept):
            s = _score(tier, quality)
            if leaf_id not in raw or s > raw[leaf_id][1]:
                raw[leaf_id] = (tier, s)

    kept = {lid: v for lid, v in raw.items() if v[1] >= p12config.KEEP_FLOOR}
    if not kept:
        return [], {"concept": concept, "broadened": broadened,
                    "n_raw": len(raw), "n_kept": 0, "hits": []}

    rows = conn.execute(
        "SELECT leaf_id, leaf_name, l1, l2 FROM leaf WHERE leaf_id = ANY(%s)",
        (sorted(kept),)).fetchall()
    hits = [Hit(r[0], r[1], r[2], r[3], kept[r[0]][1], kept[r[0]][0], concept)
            for r in rows]
    hits.sort(key=lambda h: (-h.score, h.leaf_name))
    hits = hits[:p12config.RETRIEVE_PER_CONCEPT]

    return hits, {"concept": concept, "broadened": broadened,
                  "n_raw": len(raw), "n_kept": len(hits),
                  "hits": [h.as_dict() for h in hits]}


# ---------------------------------------------------------------------------
# whole-plan retrieval
# ---------------------------------------------------------------------------

def retrieve_for_plan(conn, plan) -> Retrieval:
    """Every need group, every concept, merged with diversity preserved.

    DIVERSITY IS STRUCTURAL, NOT A RERANKER (§13). The failure mode described
    there — asking for road-trip items and getting eight soft drinks — happens
    when one flat ranking is truncated, because the strongest need floods the
    list. Here retrieval is partitioned by need group before any truncation,
    each group keeps at most RETRIEVE_PER_GROUP, and a leaf already claimed by
    an earlier (higher-priority) group cannot be claimed again. So the answer
    spans needs by construction and there is nothing to rerank.
    """
    result = Retrieval()
    claimed: set[int] = set()
    total = 0

    for group in plan.need_groups:
        if total >= p12config.RETRIEVE_TOTAL_CAP:
            break
        pw = PRIORITY_WEIGHT.get(group.priority, 0.94)
        best: dict[int, Hit] = {}

        for concept in group.search_concepts:
            hits, trace = search_concept(conn, concept)
            trace["need"] = group.need
            trace["priority"] = group.priority
            result.trace.append(trace)
            for h in hits:
                if h.leaf_id in claimed:
                    continue           # already covered by a stronger need
                h.score *= pw
                prev = best.get(h.leaf_id)
                if prev is None or h.score > prev.score:
                    best[h.leaf_id] = h

        chosen = sorted(best.values(), key=lambda h: (-h.score, h.leaf_name))
        room = min(p12config.RETRIEVE_PER_GROUP,
                   p12config.RETRIEVE_TOTAL_CAP - total)
        chosen = chosen[:max(0, room)]
        if not chosen:
            # An empty group is dropped, not padded. §20: a need with no
            # stocked answer must not become an imaginary one.
            continue
        claimed.update(h.leaf_id for h in chosen)
        total += len(chosen)
        result.groups.append(GroupResult(group.need, group.priority, chosen))

    return result
