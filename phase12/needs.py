"""Phase 12 stage 1 — the Need Engine.

THE PROBLEM IT SOLVES
---------------------
Everything before this phase went QUERY -> PRODUCT. `resolve()` asks "which
leaf is this string?", which is the right question for "atta" and the wrong
question for "I'm hosting fifteen people tonight" — that sentence names no
product at all, so the resolver correctly failed, and the shopper got an
honest refusal to a request that was perfectly answerable.

This inserts the missing step:

    QUERY -> NEEDS -> SEARCH CONCEPTS -> (retrieve.py) -> PRODUCTS

The model's job here is exactly one thing: reason about the SITUATION and say
what someone in it would need. It never names a product we stock, never sees
the catalogue's leaf names, and its output is not shown to anyone — every
concept it produces is a search string that retrieve.py must ground in the
real taxonomy before it can reach a screen (§20). That is the same
model-proposes/code-disposes boundary the rest of this project draws (D1),
moved one stage earlier.

WHY THIS IS NOT A LOOKUP TABLE
------------------------------
The obvious implementation is a dict from situation to item list. It is also
the thing this phase exists to avoid (§5): there is no finite set of
situations, and a table of them is indistinguishable from the current
behaviour for every situation not in it.

So the prompt carries THREE worked examples chosen to be structurally
different from each other — an occasion, a problem, and a recipe — and none of
them appears in the evaluation set (phase12/data/eval_queries.csv marks which
queries are seen). What generalises is the SHAPE: name the situation, break it
into needs, rank them, and write each need as things you could search for.

WHAT KEEPS IT HONEST
--------------------
- `commerce_relevance` is asked for explicitly, so the model must say when a
  topic has nothing to do with shopping instead of straining to connect it
  (§18). A low score is a legitimate, useful answer.
- The dominant need is ranked first. §6/§30: "my room is full of mosquitoes
  while studying" is a mosquito problem, not a stationery request.
- Nothing here is stored as knowledge. The plan is used for this turn and
  logged for inspection; it is never written back as an occasion, exactly as
  D14 forbids for the Phase 7 fallback.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

import p12config
import jsonsafe
import config as p1config

# The intent labels this stage assigns. Deliberately about the SHAPE of the
# request, not about which code branch handles it — chat.py already has its
# own intent set for that, and conflating the two would make one of them lie.
INTENT_TYPES = {
    "product_search",     # names a thing: "coke zero", "2 kg atta"
    "occasion_planning",  # an event to prepare for
    "problem_solving",    # something is going wrong
    "recipe",             # a dish to cook
    "trip",               # travel/journey
    "setup",              # improving a space: desk, car, room
    "gifting",
    "browse",             # naming a shelf
    "off_topic",          # not shopping at all
}

PRIORITIES = ("essential", "useful", "optional")

NEEDS_SYSTEM = (
    "You work out what a person NEEDS from what they said, for an Indian "
    "quick-commerce store. You never name specific products or brands — you "
    "name NEEDS and the kinds of things that meet them.\n"
    "Return STRICT JSON only, no prose, no markdown.\n"
    'Shape: {"intent_type": "<type>", "context": {<short keys>}, '
    '"commerce_relevance": <0.0-1.0>, "need_groups": [{"need": "<short '
    'label>", "priority": "essential|useful|optional", "search_concepts": '
    '["<searchable product type>", ...]}]}\n'
    "\n"
    "intent_type is one of: product_search, occasion_planning, "
    "problem_solving, recipe, trip, setup, gifting, browse, off_topic.\n"
    "\n"
    "context holds only what the person actually said: occasion, people, "
    "when, place, vehicle, dish, budget. Omit anything they did not say — "
    "never guess a number.\n"
    "\n"
    "commerce_relevance is how naturally this topic connects to things a "
    "grocery and household store sells. 0.9 = they are clearly shopping. "
    "0.5 = a topic with a plausible product link. 0.1 = no real connection. "
    "Be honest and score low when it is low.\n"
    "\n"
    "search_concepts are GENERIC PRODUCT TYPES a shop could stock "
    '("mosquito repellent", "electrolyte drink", "cable organiser"). Never a '
    "brand, never a specific model, never a full sentence.\n"
    "\n"
    "RULES:\n"
    "- Put the person's MAIN problem first. If they mention a place or a "
    "reason in passing, do not let it take over: someone cleaning a laptop "
    "screen before college needs cleaning things, not stationery.\n"
    "- Rank honestly: essential is what the situation fails without.\n"
    "- 2 to 5 need groups for a situation; 1 is right for a plain product "
    "request.\n"
    "- If it is off_topic, still give need_groups for anything genuinely "
    "related, or an empty list if nothing is. Do not force a connection.\n"
    "- Scale nothing you were not told. If they said how many people, put it "
    "in context; if not, leave it out."
)

# Three worked examples, structurally different on purpose. They teach the
# pattern; they are NOT a lookup table, and none of them appears in the
# evaluation set.
NEEDS_FEWSHOT = """Examples:

message: "friends are coming over to watch the match tonight"
{"intent_type": "occasion_planning",
 "context": {"occasion": "watching a match with friends", "when": "tonight"},
 "commerce_relevance": 0.95,
 "need_groups": [
   {"need": "snacks to share", "priority": "essential",
    "search_concepts": ["potato chips", "namkeen", "popcorn", "nachos"]},
   {"need": "cold drinks", "priority": "essential",
    "search_concepts": ["soft drink", "cola", "juice", "soda"]},
   {"need": "serving and cleanup", "priority": "useful",
    "search_concepts": ["paper napkins", "disposable plates", "tissue roll"]},
   {"need": "something sweet", "priority": "optional",
    "search_concepts": ["chocolate", "ice cream"]}]}

message: "the mirror in my bathroom keeps fogging up"
{"intent_type": "problem_solving",
 "context": {"place": "bathroom"},
 "commerce_relevance": 0.6,
 "need_groups": [
   {"need": "clearing and wiping the glass", "priority": "essential",
    "search_concepts": ["glass cleaner", "microfibre cloth", "squeegee"]},
   {"need": "managing bathroom damp", "priority": "useful",
    "search_concepts": ["moisture absorber", "exhaust fan"]}]}

message: "i want to make lemon rice"
{"intent_type": "recipe",
 "context": {"dish": "lemon rice"},
 "commerce_relevance": 0.95,
 "need_groups": [
   {"need": "base", "priority": "essential",
    "search_concepts": ["rice", "lemon"]},
   {"need": "tempering", "priority": "essential",
    "search_concepts": ["mustard seeds", "curry leaves", "groundnut oil",
                        "turmeric powder", "dry red chilli"]},
   {"need": "crunch", "priority": "useful",
    "search_concepts": ["peanuts", "chana dal", "cashew"]}]}
"""


@dataclass
class NeedGroup:
    need: str
    priority: str
    search_concepts: list[str]

    def as_dict(self) -> dict:
        return {"need": self.need, "priority": self.priority,
                "search_concepts": list(self.search_concepts)}


@dataclass
class NeedPlan:
    query: str
    intent_type: str = "product_search"
    context: dict = field(default_factory=dict)
    commerce_relevance: float = 0.5
    need_groups: list[NeedGroup] = field(default_factory=list)
    source: str = "none"          # groq | deterministic | none
    ms: int = 0

    @property
    def is_empty(self) -> bool:
        return not any(g.search_concepts for g in self.need_groups)

    @property
    def all_concepts(self) -> list[str]:
        out, seen = [], set()
        for g in self.need_groups:
            for c in g.search_concepts:
                if c not in seen:
                    seen.add(c)
                    out.append(c)
        return out

    def as_dict(self) -> dict:
        return {"intent_type": self.intent_type, "context": self.context,
                "commerce_relevance": self.commerce_relevance,
                "need_groups": [g.as_dict() for g in self.need_groups],
                "source": self.source}


_CONCEPT_STRIP = re.compile(r"[^a-z0-9 &'/-]+")


def _clean_concept(v) -> str:
    """A concept is a short searchable noun phrase. Anything longer is the
    model writing prose into the field, and prose does not retrieve."""
    t = _CONCEPT_STRIP.sub(" ", str(v or "").lower()).strip()
    t = " ".join(t.split())
    if not t or len(t) > 40 or len(t.split()) > 5:
        return ""
    return t


def _clean_context(raw) -> dict:
    """Only short scalar values, only keys we recognise. A model that returns
    a nested object or an essay for `occasion` gets it dropped rather than
    stored — this dict is rendered into a reply, so it has to stay small."""
    allowed = {"occasion", "people", "when", "place", "vehicle", "dish",
               "budget", "duration", "activity"}
    out: dict = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        k = str(k).strip().lower()
        if k not in allowed or isinstance(v, (dict, list)):
            continue
        s = str(v).strip()
        if s and len(s) <= 60:
            out[k] = s
    return out


def parse_plan(query: str, content: str | None) -> NeedPlan | None:
    """Validate model output into a NeedPlan, or None.

    Every field is checked; nothing is trusted through. An unknown
    intent_type, like chat.py's unknown intent (6.2), is a failed
    classification rather than a new category.
    """
    data = jsonsafe.loads(content)
    if not data:
        return None

    intent = str(data.get("intent_type") or "").strip().lower()
    if intent not in INTENT_TYPES:
        intent = "product_search"

    try:
        rel = float(data.get("commerce_relevance"))
    except (TypeError, ValueError):
        rel = 0.5
    rel = max(0.0, min(1.0, rel))

    groups: list[NeedGroup] = []
    raw_groups = data.get("need_groups")
    for g in raw_groups if isinstance(raw_groups, list) else []:
        if not isinstance(g, dict):
            continue
        need = " ".join(str(g.get("need") or "").split())[:48]
        if not need:
            continue
        prio = str(g.get("priority") or "").strip().lower()
        if prio not in PRIORITIES:
            prio = "useful"
        concepts, seen = [], set()
        raw_c = g.get("search_concepts")
        for c in raw_c if isinstance(raw_c, list) else []:
            cc = _clean_concept(c)
            if cc and cc not in seen:
                seen.add(cc)
                concepts.append(cc)
            if len(concepts) >= p12config.NEED_MAX_CONCEPTS:
                break
        if not concepts:
            continue
        groups.append(NeedGroup(need, prio, concepts))
        if len(groups) >= p12config.NEED_MAX_GROUPS:
            break

    # Essentials first, then useful, then optional. Retrieval and the reply
    # both consume this order, so it is imposed HERE rather than trusted from
    # the model — a model that returns them shuffled would otherwise silently
    # decide which needs get the remaining slots under RETRIEVE_TOTAL_CAP.
    order = {p: i for i, p in enumerate(PRIORITIES)}
    groups.sort(key=lambda g: order.get(g.priority, 1))

    return NeedPlan(query=query, intent_type=intent,
                    context=_clean_context(data.get("context")),
                    commerce_relevance=rel, need_groups=groups, source="groq")


def deterministic_plan(query: str) -> NeedPlan:
    """The no-model fallback.

    Not a situation reasoner — it cannot be, that is the model's job. It
    degrades to what the app already did before this phase: treat the message
    as one search concept and let the deterministic resolver try. That keeps
    a Groq outage at "Phase 12 stops helping" rather than "chat stops
    working", the same contract classify_deterministic() keeps in chat.py.
    """
    q = " ".join((query or "").split())[:80]
    if not q:
        return NeedPlan(query=query, source="deterministic", need_groups=[])
    return NeedPlan(
        query=query, intent_type="product_search", commerce_relevance=0.5,
        need_groups=[NeedGroup("what you asked for", "essential", [q.lower()])],
        source="deterministic")


def _history_block(history: list[dict] | None) -> str:
    """Recent turns, so "anything else?" means something (§22).

    Bounded to NEED_HISTORY_TURNS and to short excerpts — §23 is explicit that
    the runtime prompt must not grow without limit, and a long chat would
    otherwise push the few-shot examples out of the model's attention.
    """
    if not history:
        return ""
    recent = [h for h in history if h.get("text")][-p12config.NEED_HISTORY_TURNS:]
    if not recent:
        return ""
    lines = "\n".join(f'  {h["role"]}: {str(h["text"])[:120]}' for h in recent)
    return f"\nRecent conversation (for context only):\n{lines}\n"


def build_plan(query: str, history: list[dict] | None = None,
               catalogue_hint: str = "") -> NeedPlan:
    """ONE bounded Groq call. Falls back deterministically on any failure.

    `catalogue_hint` is the compact L1 list from retrieve.catalogue_hint() —
    §10's taxonomy safety net. It tells the model what KINDS of things this
    shop plausibly has, so it proposes concepts that can actually be grounded
    instead of ones that never resolve. It is a hint, not a constraint: the
    model is not shown leaf names and cannot pick one.
    """
    started = time.time()
    q = (query or "").strip()
    if not q:
        return NeedPlan(query=query, source="none")

    try:
        p1config.add_parent_to_path()
        from phase0.llm.groq_client import GroqClient
        client = GroqClient()
        hint = (f"\nThis shop stocks roughly these kinds of things: "
                f"{catalogue_hint}.\n") if catalogue_hint else ""
        content, _ = client.chat(
            [{"role": "system", "content": NEEDS_SYSTEM},
             {"role": "user", "content":
              f"{NEEDS_FEWSHOT}{hint}{_history_block(history)}\n"
              f'Now do this one:\nmessage: "{q[:300]}"'}],
            max_tokens=p12config.NEED_MAX_TOKENS,
            temperature=p1config.GROQ_TEMPERATURE)
    except Exception:
        plan = deterministic_plan(query)
        plan.ms = int((time.time() - started) * 1000)
        return plan

    plan = parse_plan(query, content) or deterministic_plan(query)
    plan.ms = int((time.time() - started) * 1000)
    return plan
