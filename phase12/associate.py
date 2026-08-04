"""Phase 12 stage 3 — dynamic commerce association for off-topic messages.

WHAT WAS WRONG BEFORE
---------------------
phase7/pivot.py picks something to pitch when a message isn't shopping. Its
cascade ends in `_seeded_evergreen_pick()`, which selects a cheap leaf from
five hardcoded L1s (p7config.EVERGREEN_L1S) seeded on user+date. For any topic
the earlier tiers don't recognise — which is most topics — that is the entire
behaviour: a product with no relationship to what was said.

That is the "anyway, want a ball pen?" complaint, and it is structural rather
than a tuning problem. `_topic_pick()` only matches a single word of the
message against AUTHORED synonyms, so "when is the new Spider-Man movie" finds
nothing (no leaf has the literal synonym "spider"), falls through, and pitches
whatever the seed picked. The catalogue meanwhile contains a Superhero action
figure, a Character poster, a Fandom phone case and a Character backpack —
every one of them a genuinely relevant answer that the old path could not
reach.

WHAT THIS DOES INSTEAD
----------------------
    topic -> entities/theme -> commerce concepts -> REAL retrieval -> gate

The model names the theme and proposes concepts. retrieve.py grounds them in
the catalogue exactly as it does for a shopping query — same tiers, same
floors, same refusal to invent. Then a gate decides whether a pitch is
warranted at all, from two independent signals:

  1. how naturally the topic connects to a shop (`commerce_relevance`,
     produced by the model and deliberately allowed to be low), and
  2. whether retrieval actually found something good.

Both must pass. A high-relevance topic with no stock gets no pitch; a
well-stocked match for a topic with no commercial connection gets no pitch
either. §18's three bands fall out of this rather than being special-cased.

THERE IS NO FALLBACK PRODUCT
----------------------------
`associate()` returns None when nothing qualifies, and None means the caller
says something conversational and sells nothing (§16, §21). That is the whole
point of the module and it is the one behaviour that must not be "improved"
later by adding a default.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

import p12config
import jsonsafe
import retrieve
import config as p1config

ASSOCIATE_SYSTEM = (
    "A shopper said something that is not a shopping request. Work out what "
    "it is ABOUT, and what a general store could plausibly sell that connects "
    "to it.\n"
    "Return STRICT JSON only, no prose, no markdown.\n"
    'Shape: {"theme": "<short label>", "entities": ["<name or topic>", ...], '
    '"is_situation": <true|false>, "commerce_relevance": <0.0-1.0>, '
    '"concepts": ["<generic product type>", ...]}\n'
    "\n"
    "is_situation is true when the person is describing something in THEIR "
    "OWN LIFE that they might need to buy things for — a problem they have, "
    "an event they are preparing for, a trip, a task, a mess. It is false "
    "when they are asking about the world, about a fact, about a film or a "
    "game or a match, or just making conversation.\n"
    '  "my car smells weird"          -> true  (their problem)\n'
    '  "when is the new Batman film"  -> false (a question about the world)\n'
    '  "i hate mondays"               -> false (conversation)\n'
    "\n"
    "commerce_relevance is how naturally this topic connects to things a shop "
    "sells:\n"
    "  0.8-1.0  they are effectively about to shop (a date, a party, a trip)\n"
    "  0.4-0.7  a topic with a real but indirect product link (a film, a "
    "game, a sport, the weather)\n"
    "  0.0-0.3  no genuine connection (abstract questions, general knowledge, "
    "moods with no product answer)\n"
    "Score honestly. A low score is a correct and useful answer — it is much "
    "better than inventing a link.\n"
    "\n"
    "concepts are GENERIC PRODUCT TYPES, never brands and never sentences. "
    "Return [] when there is no honest connection.\n"
    "\n"
    "Never answer the user's actual question and never state a fact, date, "
    "name or result about it. You are only classifying the topic."
)

# Two examples: one with a real product link, one deliberately without. The
# second matters more — it is what teaches the model that returning nothing is
# a valid outcome, which is the behaviour §18 and §21 actually need. Neither
# appears in the evaluation set.
ASSOCIATE_FEWSHOT = """Examples:

message: "did you watch the F1 race yesterday"
{"theme": "motorsport", "entities": ["formula 1", "motor racing"],
 "is_situation": false, "commerce_relevance": 0.45,
 "concepts": ["sports merchandise", "die-cast car model", "snacks for watching",
              "soft drink"]}

message: "explain how compound interest works"
{"theme": "personal finance question", "entities": ["compound interest"],
 "is_situation": false, "commerce_relevance": 0.05, "concepts": []}
"""

_CONCEPT_STRIP = re.compile(r"[^a-z0-9 &'/-]+")


@dataclass
class Association:
    theme: str
    entities: list[str] = field(default_factory=list)
    is_situation: bool = False
    commerce_relevance: float = 0.0
    concepts: list[str] = field(default_factory=list)
    hits: list = field(default_factory=list)     # retrieve.Hit
    band: str = "low"                            # high | medium | low
    source: str = "none"
    ms: int = 0

    @property
    def best(self):
        return self.hits[0] if self.hits else None

    def as_dict(self) -> dict:
        return {"theme": self.theme, "entities": self.entities,
                "is_situation": self.is_situation,
                "commerce_relevance": self.commerce_relevance,
                "concepts": self.concepts, "band": self.band,
                "source": self.source,
                "hits": [h.as_dict() for h in self.hits]}


def _clean(v) -> str:
    t = _CONCEPT_STRIP.sub(" ", str(v or "").lower()).strip()
    t = " ".join(t.split())
    return t if t and len(t) <= 40 and len(t.split()) <= 5 else ""


def _entity_variants(entity: str) -> list[str]:
    """An entity name, plus its de-spaced form.

    Character and brand names are written both ways and the catalogue picked
    one: the authored synonyms say "spiderman poster", while a shopper types
    "Spider-Man". normalise() turns the hyphen into a space, so the FTS tier
    looks for the tokens 'spider' AND 'man' and never matches the single token
    'spiderman'. Trying both spellings costs one extra indexed lookup and is
    the difference between finding the themed merchandise and not.

    Deliberately narrow: two spellings of what the model already named. It is
    not a synonym expander and must not become one.
    """
    e = _clean(entity)
    if not e:
        return []
    squashed = e.replace(" ", "").replace("-", "")
    out = [e]
    if squashed != e and len(squashed) >= 4:
        out.append(squashed)
    return out


def _band(relevance: float) -> str:
    if relevance >= p12config.RELEVANCE_HIGH:
        return "high"
    if relevance >= p12config.RELEVANCE_MEDIUM:
        return "medium"
    return "low"


def parse_association(content: str | None) -> Association | None:
    data = jsonsafe.loads(content)
    if not data:
        return None
    try:
        rel = float(data.get("commerce_relevance"))
    except (TypeError, ValueError):
        rel = 0.0
    rel = max(0.0, min(1.0, rel))

    concepts, seen = [], set()
    raw = data.get("concepts")
    for c in raw if isinstance(raw, list) else []:
        cc = _clean(c)
        if cc and cc not in seen:
            seen.add(cc)
            concepts.append(cc)
        if len(concepts) >= p12config.ASSOCIATE_MAX_CONCEPTS:
            break

    ents = [e for e in (_clean(x) for x in (data.get("entities") or []))
            if e][:5]
    return Association(theme=_clean(data.get("theme")) or "that",
                       entities=ents,
                       is_situation=bool(data.get("is_situation")),
                       commerce_relevance=rel,
                       concepts=concepts, band=_band(rel), source="groq")


def associate(conn, text: str) -> Association | None:
    """Topic -> grounded, gated commerce association. None means: sell nothing.

    Returning None is the DEFAULT outcome, not an error path. It happens
    whenever the model declines to connect the topic, whenever retrieval finds
    nothing that clears the floor, and whenever the gate below is not met.
    """
    started = time.time()
    if not (text or "").strip():
        return None

    try:
        p1config.add_parent_to_path()
        from phase0.llm.groq_client import GroqClient
        client = GroqClient()
        content, _ = client.chat(
            [{"role": "system", "content": ASSOCIATE_SYSTEM},
             {"role": "user", "content":
              f'{ASSOCIATE_FEWSHOT}\nNow do this one:\nmessage: "{text[:250]}"'}],
            max_tokens=p12config.ASSOCIATE_MAX_TOKENS,
            temperature=p1config.GROQ_TEMPERATURE)
    except Exception:
        # No model, no association. Deliberately NOT falling back to a
        # deterministic pick — a pick with no topic behind it is exactly the
        # behaviour this module exists to delete.
        return None

    assoc = parse_association(content)
    if assoc is None:
        return None
    assoc.ms = int((time.time() - started) * 1000)

    # §18 LOW: do not even look. Retrieval on an unrelated topic can only
    # produce a coincidence, and a coincidence rendered as a pitch is
    # indistinguishable from the old behaviour.
    if assoc.band == "low" or not assoc.concepts:
        return assoc if assoc.concepts or assoc.entities else None

    # ENTITY MATCHES AND CONCEPT MATCHES ARE RANKED SEPARATELY, entities
    # first — not merged into one score.
    #
    # Without any entity search, "when is the new Spider-Man movie" retrieved
    # Popcorn: the model proposed generic concepts (popcorn, cinema tickets,
    # film merchandise) and nothing ever searched for "Spider-Man" itself,
    # even though the catalogue carries a Character poster and a Character
    # backpack whose authored synonyms literally include "spiderman poster"
    # and "spiderman bag".
    #
    # Merging the two with a bonus was the first attempt and it was the wrong
    # shape: Popcorn is an EXACT match for the concept "popcorn" and so scores
    # 1.00, which no bonus can beat without also letting a weak entity match
    # beat a perfect concept one. But the comparison was never really about
    # match strength — a themed product is a better answer than a generic
    # bridge whenever one exists at all, which is §16's whole point. So that
    # is expressed as ordering, and there is no constant to tune.
    ent_best: dict[int, object] = {}
    for entity in assoc.entities:
        for variant in _entity_variants(entity):
            hits, _t = retrieve.search_concept(conn, variant)
            for h in hits:
                prev = ent_best.get(h.leaf_id)
                if prev is None or h.score > prev.score:
                    ent_best[h.leaf_id] = h

    con_best: dict[int, object] = {}
    for concept in assoc.concepts:
        hits, _trace = retrieve.search_concept(conn, concept)
        for h in hits:
            if h.leaf_id in ent_best:
                continue
            prev = con_best.get(h.leaf_id)
            if prev is None or h.score > prev.score:
                con_best[h.leaf_id] = h

    def by_score(d):
        return sorted(d.values(), key=lambda h: (-h.score, h.leaf_name))

    # Entity-first ordering applies at MEDIUM, not HIGH.
    #
    # At MEDIUM the message is ABOUT something (a film, a game, a match) and
    # the themed product is the whole point of the bridge — Spider-Man
    # merchandise beats popcorn.
    #
    # At HIGH the person is effectively already shopping ("I have a date
    # tomorrow"), and there the derived concepts ARE the answer: they wanted
    # chocolates and flowers, not merchandise branded with the word "date".
    # Forcing entity-first there pushed an exact match for "candles" below
    # three leaves that merely carry a "date night" tag, which is the entity
    # rule firing where it has nothing to contribute.
    if assoc.band == "medium":
        ranked = by_score(ent_best) + by_score(con_best)
    else:
        merged = {**con_best, **ent_best}
        ranked = by_score(merged)

    # A MEDIUM topic has to earn its bridge with a genuinely good match; a
    # HIGH one is already commerce, so the normal keep floor is enough. This
    # is the second, independent gate — the model's own relevance score cannot
    # authorise a pitch on its own, and neither can a lucky retrieval.
    floor = (p12config.ASSOCIATE_MEDIUM_FLOOR if assoc.band == "medium"
             else p12config.KEEP_FLOOR)
    assoc.hits = [h for h in ranked if h.score >= floor][:3]
    return assoc


def should_pitch(assoc: Association | None) -> bool:
    """The single question the caller asks. Keeps the gate in one place so a
    future branch cannot accidentally pitch on a LOW-band association."""
    return bool(assoc and assoc.band in ("high", "medium") and assoc.hits)
