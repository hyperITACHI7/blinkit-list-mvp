"""Phase 3 — the engine (§7).

    resolve_occasion(text)            -> OccasionMatch | None
    assemble(user, text)              -> Assembly

Deterministic throughout. No model chooses what a user sees: resolution is the
Phase 1 cascade (synonym/trigram first, embedding last), gap detection is a set
difference, and ranking is arithmetic. The LLM appears exactly once, offline,
to phrase a line whose content was already decided (copy_layer.py).

Every departure from §7 is an edgecase correction and is cited inline.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import p3config
from budget import Budget, parse_budget, strip_budget
from resolve import normalise, resolve, EMBED_FLOOR

# --- occasion embedding tier is OFF, on the same evidence as D3 --------------
# resolve_occasion() had its own copy of the product resolver's embedding
# fallback — same model, same ~0.55 floor, never measured until 2026-07-29.
# Reproduced live: 'matar paneer' -> Palak paneer (0.681), 'kadhai paneer' ->
# Shahi paneer (0.788), 'biryani rice' -> Jeera rice (0.684). Same failure
# mode as D3: wrong answers score higher than right ones would, so no threshold
# cleanly separates them. Disabled rather than tuned — see [[05-decisions#D13]].
ENABLE_OCCASION_EMBEDDING_TIER = False

# --- natural-question wrapper strip — regression found 2026-07-29 ------------
# exact/alias matching only ever compared the ENTIRE normalised string against
# `phrase`/`aliases`. Disabling the embedding tier above was correct (it fixed
# a real wrong-dish bug), but the embedding tier had been silently doing a
# SECOND job too: its cosine-similarity fuzziness tolerated wrapper words, so
# "what do i need for rajma" still landed near enough to `phrase='rajma'` to
# match. With it off, that phrasing returns None for EVERY occasion, including
# all 22 that were previously servable — not just the new dishes. The app's own
# ghost-text placeholder is literally "try: what do I need for {X}?"
# (phase4/static/app.js), so this broke the product's own suggested phrasing.
#
# Fixed deterministically, same shape as budget.py's strip_budget() — a plain
# regex over known lead-in phrases, tried only as a FALLBACK after the exact
# phrase is tried unstripped, so nothing that worked before can regress.
#
# 'for' is OPTIONAL everywhere below, found 2026-07-30: every real call site
# (assemble(), detect_multi_intent()) runs strip_budget() on the text FIRST,
# and strip_budget() unconditionally deletes the bare word 'for' as budget
# noise ("rajma for 4 people"). By the time resolve_occasion() sees the
# text, 'for' is already gone — so a wrapper pattern that REQUIRES 'for'
# never fires in production, only in a direct/unit-test call that bypasses
# strip_budget(). This was true even before today: 'what do I need for X'
# (the app's own ghost-text placeholder) never actually matched via the real
# chat path. Making 'for' optional fixes both callers at once.
_OCCASION_WRAPPER = re.compile(
    r"^(what\s+(do|would|will)\s+i\s+need\s+((for|to\s+(make|buy|get))\s+)?|"
    r"what\s+should\s+i\s+(have|get|buy)\s+(for\s+)?|"
    r"what\s*(s|\s+is)\s+needed\s+(for\s+)?|"
    r"what\s+do\s+i\s+need\s+to\s+(make|buy|get)\s+(for\s+)?|"
    r"ingredients?\s+(for\s+)?|"
    r"items?\s+(i\s+)?need(ed)?\s+(for\s+)?|"
    r"shopping\s+list\s+(for\s+)?|"
    r"get\s+me\s+a\s+list\s+of\s+\w+\s+(for\s+)?|"
    r"i\s+(want|need)\s+to\s+make\s+|"
    r"how\s+(do\s+i|to)\s+make\s+)",
    re.I,
)

# 'what should i have for MY pc setup' strips the wrapper down to 'my pc
# setup' -- no occasion phrase starts with a determiner, so this is a purely
# additive second pass, same non-regressing discipline as the wrapper itself.
#
# 'a' and 'an' were missing until 2026-07-31, which meant 'what do I need
# for a birthday party' resolved to NOTHING while 'what do I need for the
# birthday party' worked -- an article's worth of difference between a
# curated list and a fallback. Found while testing something else; no
# occasion phrase in the table starts with an article either, so adding
# them cannot shadow a real match.
_LEADING_POSSESSIVE = re.compile(r"^(my|the|a|an)\s+", re.I)


def strip_occasion_wrapper(q: str) -> str:
    """Strip a leading natural-language question wrapper from an ALREADY
    NORMALISED query — 'what do i need for rajma' -> 'rajma'. Not a resolution
    tier and not a guess: it only removes lead-in words, never touches the
    part of the string that becomes the actual match key."""
    stripped = _OCCASION_WRAPPER.sub("", q, count=1).strip()
    stripped = _LEADING_POSSESSIVE.sub("", stripped).strip()
    return stripped


# ---------------------------------------------------------------------------
# results
# ---------------------------------------------------------------------------
@dataclass
class OccasionMatch:
    occasion_id: int
    phrase: str
    canonical_name: str
    kind: str
    servable: bool
    sensitive: bool
    ask_budget: bool
    ask_quantity: bool
    quantity_unit_label: str | None
    confidence: float
    match_kind: str          # exact | alias | embedding


@dataclass
class ListItem:
    leaf_id: int
    leaf_name: str
    l1: str
    l2: str
    strength: float
    have: bool               # already in cart/history/list
    price_paise: int | None


@dataclass
class Suggestion:
    leaf_id: int
    leaf_name: str
    l1: str
    l2: str
    score: float
    strength: float
    same_l1: bool
    same_l2: bool
    price_paise: int
    reason_code: str


@dataclass
class Assembly:
    """Everything the surface needs, plus WHY it is empty when it is.

    `outcome` distinguishes states a naive API would collapse into "no
    suggestion" — abstained, nothing affordable, nothing left to suggest, and
    the occasion not being servable are four different things and the UI must
    say four different sentences.
    """
    outcome: str             # ok | unserved | abstained | ask_budget | unresolved
    message: str
    occasion: OccasionMatch | None = None
    budget: Budget | None = None
    items: list[ListItem] = field(default_factory=list)
    suggestion: Suggestion | None = None
    suggestion_blocked: str | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def total_paise(self) -> int:
        return sum(i.price_paise or 0 for i in self.items if i.have)

    @property
    def headroom_paise(self) -> int | None:
        if not self.budget or not self.budget.stated:
            return None
        return max(0, self.budget.paise - self.total_paise)


@dataclass
class DraftLine:
    leaf_id: int
    leaf_name: str
    l1: str
    l2: str
    strength: float
    unit_qty: int
    unit_price_paise: int | None
    line_total_paise: int | None


@dataclass
class Draft:
    """Output of build_draft() -- a clarify-then-draft candidate list, not
    yet written to list_line. `excluded_for_budget` is never a silent drop
    (D6/cart_omission precedent): every cut item is named, never hidden."""
    occasion: OccasionMatch
    quantity_n: int | None
    budget_paise: int | None
    items: list[DraftLine] = field(default_factory=list)
    excluded_for_budget: list[DraftLine] = field(default_factory=list)

    @property
    def total_paise(self) -> int:
        return sum(i.line_total_paise or 0 for i in self.items)


# ---------------------------------------------------------------------------
# occasion resolution — edgecaseMVP.md 2.4
# ---------------------------------------------------------------------------
def resolve_occasion(conn, text: str, embedder=None) -> OccasionMatch | None:
    """§7's assemble() assumed the occasion was already resolved, but nothing
    performed that resolution. Users type "bday party", not "birthday party"."""
    q = normalise(text)
    if not q:
        return None

    # Tried in order: the string AS TYPED first (so anything that already
    # matched keeps matching, unchanged), then the wrapper-stripped fallback
    # only if the first attempt found nothing. `candidates` de-duplicates the
    # no-op case where there was no wrapper to strip.
    stripped = strip_occasion_wrapper(q)
    candidates = [q] if stripped == q else [q, stripped]

    for candidate in candidates:
        if not candidate:
            continue
        row = conn.execute(
            """
            SELECT occasion_id, phrase, canonical_name, kind, servable, sensitive,
                   ask_budget, ask_quantity, quantity_unit_label
            FROM occasion WHERE phrase = %s LIMIT 1
            """, (candidate,)).fetchone()
        if row:
            return OccasionMatch(*row, confidence=1.0, match_kind="exact")

        row = conn.execute(
            """
            SELECT occasion_id, phrase, canonical_name, kind, servable, sensitive,
                   ask_budget, ask_quantity, quantity_unit_label
            FROM occasion WHERE %s = ANY(aliases) LIMIT 1
            """, (candidate,)).fetchone()
        if row:
            return OccasionMatch(*row, confidence=0.95, match_kind="alias")

    if ENABLE_OCCASION_EMBEDDING_TIER and embedder is not None:
        vec = embedder.encode(q, normalize_embeddings=True)
        lit = "[" + ",".join(f"{x:.6f}" for x in vec.tolist()) + "]"
        row = conn.execute(
            """
            SELECT occasion_id, phrase, canonical_name, kind, servable, sensitive,
                   ask_budget, ask_quantity, quantity_unit_label,
                   1 - (embedding <=> %s::vector) AS cos
            FROM occasion WHERE embedding IS NOT NULL
            ORDER BY embedding <=> %s::vector LIMIT 1
            """, (lit, lit)).fetchone()
        if row and float(row[9]) >= EMBED_FLOOR:
            return OccasionMatch(*row[:9], confidence=round(float(row[9]), 3),
                                 match_kind="embedding")
    return None


def detect_multi_intent(conn, text: str, embedder=None) -> list[OccasionMatch]:
    """edgecaseMVP.md 3.7 — "birthday party and the weekly groceries".

    One occasion_id cannot represent two intents. v1 resolves the
    highest-confidence single occasion and SAYS SO rather than silently
    merging them into a confused list.
    """
    parts = [p for p in __import__("re").split(r"\s+(?:and|plus|\+|,|&)\s+", text)
             if p.strip()]
    if len(parts) < 2:
        return []
    found = []
    for p in parts:
        m = resolve_occasion(conn, strip_budget(p), embedder)
        if m:
            found.append(m)
    seen, uniq = set(), []
    for m in found:
        if m.occasion_id not in seen:
            seen.add(m.occasion_id)
            uniq.append(m)
    return uniq


# ---------------------------------------------------------------------------
# deny-list — §7.2, made two-sided per edgecaseMVP.md 3.9
# ---------------------------------------------------------------------------
def check_abstain(conn, user_id: str, occasion: OccasionMatch | None,
                  basket_leaf_ids: list[int]) -> str | None:
    """Returns an abstention trigger, or None.

    Two-sided (3.9): sensitive leaves are excluded both as TRIGGERS (a
    sensitive item in the basket silences the engine) and as CANDIDATES (never
    suggested — enforced in gap detection). Both are made explicit here rather
    than left implicit in one query.

    Sensitive OCCASIONS are checked too (2.5): §7.2 only guarded cart leaves,
    so "someone unwell" never touched a cart leaf and the H18 guard had a hole.
    """
    if occasion is not None and occasion.sensitive:
        _log_abstention(conn, user_id, occasion.occasion_id,
                        "sensitive_occasion", occasion.phrase)
        return "sensitive_occasion"

    if basket_leaf_ids:
        hit = conn.execute(
            "SELECT leaf_name FROM leaf WHERE leaf_id = ANY(%s) AND sensitive LIMIT 1",
            (basket_leaf_ids,)).fetchone()
        if hit:
            _log_abstention(conn, user_id,
                            occasion.occasion_id if occasion else None,
                            "sensitive_leaf_in_cart", hit[0])
            return "sensitive_leaf_in_cart"
    return None


def _log_abstention(conn, user_id, occasion_id, trigger, detail) -> None:
    conn.execute(
        "INSERT INTO abstention_log (user_id, occasion_id, trigger, detail) "
        "VALUES (%s, %s, %s, %s)", (user_id, occasion_id, trigger, detail))


# ---------------------------------------------------------------------------
# gap detection — §7.3 plus corrections
# ---------------------------------------------------------------------------
def occasion_items(conn, occasion_id: int, owned: set[int]) -> list[ListItem]:
    """The full accepted list for an occasion, marked have/missing."""
    rows = conn.execute(
        """
        SELECT ol.leaf_id, l.leaf_name, l.l1, l.l2, ol.strength,
               (SELECT min(price_paise) FROM product p WHERE p.leaf_id = ol.leaf_id)
        FROM occasion_leaf ol JOIN leaf l USING (leaf_id)
        WHERE ol.occasion_id = %s
          AND ol.status IN ('auto_accept', 'human_confirmed')
          AND NOT l.sensitive          -- 3.9: never a candidate
          AND l.servable               -- 1.8: a leaf with no products cannot render
        ORDER BY ol.strength DESC, l.leaf_name
        """, (occasion_id,)).fetchall()
    return [ListItem(r[0], r[1], r[2], r[3], float(r[4]), r[0] in owned, r[5])
            for r in rows]


def build_draft(conn, occ: OccasionMatch, quantity_n: int | None,
                budget_paise: int | None) -> Draft:
    """Phase 8 -- clarify-then-draft. No model anywhere in this path (D1):
    quantities and budget-fit are pure arithmetic over authored coverage
    data, same as every other product/leaf/quantity decision in this file.

    unit_qty = max(1, ceil(quantity_n / coverage)) when the occasion asks a
    quantity question and one was given; occasions that skip it (a gift is
    inherently single-recipient) always order exactly one of each, matching
    today's existing, already-tested behavior.

    Budget filtering is greedy-by-strength inclusion (strength DESC, then
    leaf_name for a deterministic tiebreak -- the same discipline cart.py
    already uses on product_id). Cut items go to excluded_for_budget, never
    silently dropped.
    """
    rows = conn.execute(
        """
        SELECT ol.leaf_id, l.leaf_name, l.l1, l.l2, ol.strength,
               (SELECT min(price_paise) FROM product p WHERE p.leaf_id = ol.leaf_id),
               COALESCE(olq.coverage, 1)
        FROM occasion_leaf ol
        JOIN leaf l USING (leaf_id)
        LEFT JOIN occasion_leaf_qty olq
          ON olq.occasion_id = ol.occasion_id AND olq.leaf_id = ol.leaf_id
        WHERE ol.occasion_id = %s
          AND ol.status IN ('auto_accept', 'human_confirmed')
          AND NOT l.sensitive
          AND l.servable
        ORDER BY ol.strength DESC, l.leaf_name
        """, (occ.occasion_id,)).fetchall()

    lines: list[DraftLine] = []
    for leaf_id, leaf_name, l1, l2, strength, price_paise, coverage in rows:
        if occ.ask_quantity and quantity_n is not None:
            unit_qty = max(1, math.ceil(quantity_n / float(coverage)))
        else:
            unit_qty = 1
        line_total = unit_qty * price_paise if price_paise is not None else None
        lines.append(DraftLine(leaf_id, leaf_name, l1, l2, float(strength),
                               unit_qty, price_paise, line_total))

    if budget_paise is None:
        return Draft(occ, quantity_n, budget_paise, items=lines)

    ordered = sorted(lines, key=lambda ln: (-ln.strength, ln.leaf_name))
    running = 0
    included_ids: set[int] = set()
    for ln in ordered:
        cost = ln.line_total_paise
        if cost is not None and running + cost <= budget_paise:
            included_ids.add(ln.leaf_id)
            running += cost

    items = [ln for ln in lines if ln.leaf_id in included_ids]
    excluded = [ln for ln in lines if ln.leaf_id not in included_ids]
    return Draft(occ, quantity_n, budget_paise, items=items, excluded_for_budget=excluded)


def find_gaps(conn, occasion_id: int, exclude: set[int]) -> list[ListItem]:
    """Set difference. No model in the decision path.

    `exclude` is cart UNION history UNION **the user's own list** — §7.3 omitted
    the list, so the engine could suggest an item the user had just written down
    themselves, which is the most obviously broken output possible (3.2).

    `ubiquitous` is excluded (2.3): without it every recipe suggests salt and
    the product becomes the "no bread in cart" machine the gating spike exists
    to detect.
    """
    rows = conn.execute(
        """
        SELECT ol.leaf_id, l.leaf_name, l.l1, l.l2, ol.strength,
               (SELECT min(price_paise) FROM product p WHERE p.leaf_id = ol.leaf_id)
        FROM occasion_leaf ol JOIN leaf l USING (leaf_id)
        WHERE ol.occasion_id = %s
          AND ol.status IN ('auto_accept', 'human_confirmed')
          AND NOT (ol.leaf_id = ANY(%s))
          AND NOT l.sensitive
          AND NOT l.ubiquitous
          AND l.servable
          AND ol.strength >= %s
        ORDER BY ol.strength DESC
        """, (occasion_id, list(exclude) or [-1], p3config.MIN_STRENGTH)).fetchall()
    return [ListItem(r[0], r[1], r[2], r[3], float(r[4]), False, r[5]) for r in rows]


# ---------------------------------------------------------------------------
# ranking — §7.4 with 3.1 and 3.3 applied
# ---------------------------------------------------------------------------
def _quota_blocked(conn, user_id: str, l1: str) -> bool:
    """Breadth quota. Unimplementable without suggestion_log (3.3)."""
    rows = conn.execute(
        "SELECT same_l1 FROM suggestion_log WHERE user_id = %s "
        "ORDER BY shown_at DESC LIMIT %s", (user_id, p3config.QUOTA_M)).fetchall()
    return sum(1 for (s,) in rows if s) >= p3config.QUOTA_K


def rank_suggestion(conn, user_id: str, gaps: list[ListItem],
                    owned_l1: set[str], owned_l2: set[str],
                    headroom_paise: int | None) -> tuple[Suggestion | None, str | None]:
    """Pick exactly one gap to surface, or none. Returns (suggestion, blocked_reason)."""
    if not gaps:
        return None, "no_gaps"

    scored: list[tuple[float, ListItem, bool, bool]] = []
    for g in gaps:
        if g.price_paise is None:
            continue
        same_l1 = g.l1 in owned_l1
        same_l2 = (g.l1, g.l2) in owned_l2

        # Binary by design (§7.4): the discovery item comes out of budget
        # HEADROOM, never out of the stated budget.
        affordable = 1 if (headroom_paise is None or g.price_paise <= headroom_paise) else 0

        cost = conn.execute(
            "SELECT consideration_cost FROM leaf WHERE leaf_id = %s",
            (g.leaf_id,)).fetchone()[0] or 1

        # Novelty bonus turns §8.3's anti-inflation guard from something
        # measured after the fact into something enforced by construction.
        novelty = 1.0 if same_l1 else p3config.NOVELTY_BONUS
        score = (g.strength * novelty * affordable) / cost
        scored.append((score, g, same_l1, same_l2))

    if not scored:
        return None, "no_priced_candidates"

    scored.sort(key=lambda t: (-t[0], t[1].leaf_name))
    best_score = scored[0][0]

    # edgecaseMVP.md 3.1 — if nothing fits headroom EVERY candidate scores 0,
    # and `ORDER BY score DESC LIMIT 1` would return an arbitrary row, surfacing
    # something the user cannot afford. Absence is a designed output.
    if best_score <= 0:
        return None, "nothing_affordable"

    for score, g, same_l1, same_l2 in scored:
        if score <= 0:
            break
        if same_l1 and _quota_blocked(conn, user_id, g.l1):
            continue                      # breadth quota — try the next one
        return Suggestion(
            leaf_id=g.leaf_id, leaf_name=g.leaf_name, l1=g.l1, l2=g.l2,
            score=round(score, 4), strength=g.strength,
            same_l1=same_l1, same_l2=same_l2,
            price_paise=g.price_paise, reason_code="occasion_gap"), None

    return None, "breadth_quota"


def log_suggestion(conn, user_id: str, occasion_id: int | None,
                   s: Suggestion) -> None:
    conn.execute(
        """
        INSERT INTO suggestion_log (user_id, leaf_id, parent_l1, parent_l2,
                                    occasion_id, same_l1, same_l2, score,
                                    reason_code)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (user_id, s.leaf_id, s.l1, s.l2, occasion_id, s.same_l1,
              s.same_l2, s.score, s.reason_code))


# ---------------------------------------------------------------------------
# assemble — the public entry point
# ---------------------------------------------------------------------------
def user_history(conn, user_id: str) -> set[int]:
    return {r[0] for r in conn.execute(
        "SELECT leaf_id FROM persona_history WHERE user_id = %s",
        (user_id,)).fetchall()}


def assemble(conn, user_id: str, text: str, embedder=None,
             extra_list: list[int] | None = None, commit: bool = True) -> Assembly:
    """Free text in, an assembled list plus at most one suggestion out."""
    budget = parse_budget(text)
    if budget.ask:
        # 3.4 — intent detected, amount unreadable. Ask; never infer.
        return Assembly("ask_budget", "What's your budget for this?", budget=budget)

    remainder = strip_budget(text)
    occ = resolve_occasion(conn, remainder, embedder)

    notes: list[str] = []
    multi = detect_multi_intent(conn, remainder, embedder)
    if len(multi) > 1:
        occ = max(multi, key=lambda m: m.confidence)
        others = [m.canonical_name for m in multi if m.occasion_id != occ.occasion_id]
        # 3.7 — say so rather than silently merging two intents.
        notes.append(f"I've built the {occ.canonical_name.lower()} list — "
                     f"add {' and '.join(others).lower()} separately.")

    if occ is None:
        return Assembly("unresolved",
                        "I don't have a good list for that yet.",
                        budget=budget, notes=notes)

    # §6.7 — an occasion below the core-recall bar is NOT served. A missing
    # feature is survivable; a confidently wrong list is not.
    if not occ.servable:
        return Assembly("unserved", "I don't have a good list for that yet.",
                        occasion=occ, budget=budget, notes=notes)

    owned = user_history(conn, user_id) | set(extra_list or [])
    items = occasion_items(conn, occ.occasion_id, owned)

    trigger = check_abstain(conn, user_id, occ, sorted(owned))
    a = Assembly("ok", "", occasion=occ, budget=budget, items=items, notes=notes)

    if trigger:
        # §7.2 — silence needs no press release. The list still renders; the
        # SUGGESTION is simply absent, with nothing said about why.
        a.suggestion_blocked = trigger
        a.message = f"{occ.canonical_name} list"
        return a

    gaps = find_gaps(conn, occ.occasion_id, owned)
    if not gaps:
        # 3.6 — this is a success and should read like one.
        a.message = "Looks like you've got everything for this."
        a.suggestion_blocked = "no_gaps"
        return a

    owned_l1 = {r[0] for r in conn.execute(
        "SELECT DISTINCT l1 FROM leaf WHERE leaf_id = ANY(%s)",
        (sorted(owned) or [-1],)).fetchall()}
    owned_l2 = {(r[0], r[1]) for r in conn.execute(
        "SELECT DISTINCT l1, l2 FROM leaf WHERE leaf_id = ANY(%s)",
        (sorted(owned) or [-1],)).fetchall()}

    s, blocked = rank_suggestion(conn, user_id, gaps, owned_l1, owned_l2,
                                 a.headroom_paise)
    a.suggestion, a.suggestion_blocked = s, blocked
    a.message = f"{occ.canonical_name} list"
    if s and commit:
        log_suggestion(conn, user_id, occ.occasion_id, s)
    return a
