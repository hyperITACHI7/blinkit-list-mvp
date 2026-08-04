"""Phase 7 Part A — the live "RAG" fallback.

Not a document corpus (compliance-first sourcing rules that out — most public
recipe data is scraped and non-redistributable). Instead: ask Groq for
candidate items, then push every candidate through the SAME taxonomy-join
resolver every other input in this app goes through (build/resolve.py).
Anything that does not resolve is dropped, never shown, never guessed.

This is phase2/sources.py's cast_vote() pattern, run live instead of at build
time. cast_vote() discards a vote if `not res.resolved`; this does the same
thing to a candidate. The only new work is providing the same taxonomy floor
to a request that has no pre-computed occasion at all.

Called ONLY from phase6/chat.py's occasion branch, and only after
resolve_occasion()'s full existing cascade (exact/alias/wrapper-strip) has
already returned None — see D14. Never called on the hot path.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import p7config
import config as p1config
from resolve import resolve


LIVE_SYSTEM = (
    "You list grocery or household items a person would need for a given "
    "phrase. Return STRICT JSON only, no prose, no markdown.\n"
    'Shape: {"items": ["<item>", ...]}\n'
    "6-12 items, common Indian grocery terms (English or common Hindi "
    "transliteration). If the phrase does not describe something a grocery "
    "list could help with, return an empty list."
)


@dataclass
class LiveItem:
    leaf_id: int
    leaf_name: str
    l1: str
    l2: str
    raw_term: str


@dataclass
class LiveFallback:
    phrase: str
    items: list[LiveItem] = field(default_factory=list)
    badge: str = "ai_suggested_unverified"


def suggest_candidates(client, phrase: str) -> list[str]:
    """ONE raw Groq call. Returns UNTRUSTED strings only — nothing here is
    ever shown or stored as fact until it survives resolve()."""
    content, _ = client.chat(
        [{"role": "system", "content": LIVE_SYSTEM},
         {"role": "user", "content": phrase[:200]}],
        max_tokens=p7config.LIVE_FALLBACK_MAX_TOKENS,
        temperature=p1config.GROQ_TEMPERATURE)

    m = re.search(r"\{.*\}", content or "", re.S)
    if not m:
        return []
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    raw = data.get("items")
    if not isinstance(raw, list):
        return []
    return [str(x).strip() for x in raw if str(x).strip()][:14]


def live_occasion_fallback(conn, phrase: str, embedder=None) -> LiveFallback | None:
    """Ask, then re-validate through the taxonomy join. Returns None on call
    failure, quota exhaustion, or zero resolved candidates — 'unresolved
    stays unresolved' is a legitimate outcome here, not a bug to route
    around. Every attempt is logged for later human curation, never for
    runtime reuse (see D14 / schema_phase7.sql)."""
    if not phrase or not phrase.strip():
        return None

    try:
        p1config.add_parent_to_path()
        from phase0.llm.groq_client import GroqClient, QuotaExhausted
        client = GroqClient()
        candidates = suggest_candidates(client, phrase)
    except Exception:
        return None

    seen_leaf_ids: set[int] = set()
    items: list[LiveItem] = []
    for term in candidates:
        res = resolve(conn, term, embedder=embedder)
        if not res.resolved:
            continue
        # Exact/synonym only — a trigram near-miss is NOT good enough here.
        # Everywhere else resolve() is fed something a shopper actually
        # typed, so a fuzzy rescue is usually a typo correction. Here the
        # input is a term the MODEL invented for a domain we may not stock
        # at all, and trigram will happily turn "dumbbell" into a plate.
        # That is D3/D13's exact failure mode (a confident wrong match
        # scoring above the right one) arriving through a new door, so it
        # gets the same answer: drop it. An empty result is a legitimate
        # outcome; a made-up one is not.
        if res.match_kind not in ("exact", "synonym"):
            continue
        row = conn.execute(
            "SELECT sensitive, servable, l2 FROM leaf WHERE leaf_id = %s",
            (res.leaf_id,)).fetchone()
        if not row or row[0] or not row[1]:
            continue                       # never surface a sensitive or unservable leaf
        if res.leaf_id in seen_leaf_ids:
            continue
        seen_leaf_ids.add(res.leaf_id)
        items.append(LiveItem(res.leaf_id, res.leaf_name, res.l1, row[2], term))
        if len(items) >= p7config.LIVE_FALLBACK_MAX_ITEMS:
            break

    conn.execute(
        "INSERT INTO live_fallback_log (phrase, raw_candidates, "
        "resolved_leaf_ids, n_proposed, n_resolved) VALUES (%s,%s,%s,%s,%s)",
        (phrase, candidates, [i.leaf_id for i in items],
         len(candidates), len(items)))

    if not items:
        return None
    return LiveFallback(phrase=phrase, items=items)
