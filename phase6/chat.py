"""Phase 6 — the chat layer.

Everything typed into the app is a message. This decides what the message
MEANT, does it, and answers.

WHAT THE MODEL DOES, AND WHAT IT MUST NEVER DO
----------------------------------------------
The model has exactly one job: label a message and pull out the item phrases
in it. It does not choose products, read prices, compute budgets, or write any
sentence that states a fact.

The reply is composed HERE, from what the deterministic layer actually did. So
the bot cannot say "added milk" unless a row was written — the sentence is
generated from the row, not from the model's belief that it asked for one.
That is Design Goal 3 with the boundary drawn at the only place it can be
enforced: the model's output is data, and the code decides.

Two structural guards, neither of them a prompt instruction:

  1. TAXONOMY JOIN (C1). Item phrases from the model are passed through the
     Phase 1 resolver. A phrase that does not resolve is either kept verbatim
     as an unrecognised line or reported as unknown — it is never mapped to a
     nearby category to make the answer look better. The model cannot name a
     leaf_id, so it cannot invent one.
  2. NO DIGITS in model-phrased text. The only sentences the model is allowed
     to write are conversational ones where no action was taken, and those are
     rejected if they contain a numeral — which structurally prevents an
     invented price or count reaching the screen.

WHEN GROQ IS UNAVAILABLE
------------------------
Quota is finite and this is the first live-request model call in the project.
`classify_deterministic()` is a full keyword classifier, not a stub: if Groq
is down, rate-limited, or unconfigured, chat keeps working with slightly
blunter intent detection. A demo that dies when a free-tier quota runs out is
not a demo.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import p6config
import config as p1config
from resolve import resolve, normalise
from budget import parse_budget
from copy_layer import get_copy

import engine
import cart as cartlib

# Phase 7 sits ON TOP of Phase 6 (live fallback + pivot persona), the same
# relationship Phase 6 has to Phase 3 — it is wired in here rather than the
# other way round because chat.py's occasion/chitchat branches are the only
# place either capability is reachable from.
_PHASE7_DIR = Path(__file__).resolve().parent.parent / "phase7"
if str(_PHASE7_DIR) not in sys.path:
    sys.path.insert(0, str(_PHASE7_DIR))
import p7config           # noqa: E402
import live_suggest       # noqa: E402
import pivot as pivotlib  # noqa: E402

# Phase 8 (clarify-then-draft) sits on Phase 6 the same way — the state
# machine lives in its own module, chat.py just checks for a pending draft
# before its own routing and defers to it.
_PHASE8_DIR = Path(__file__).resolve().parent.parent / "phase8"
if str(_PHASE8_DIR) not in sys.path:
    sys.path.insert(0, str(_PHASE8_DIR))
import draft as draftlib  # noqa: E402

# Phase 10 (category browsing) sits on Phase 6 the same way. Until this
# existed the app could only resolve a LEAF, so a category name had nowhere
# to land -- see phase10/category.py.
_PHASE10_DIR = Path(__file__).resolve().parent.parent / "phase10"
if str(_PHASE10_DIR) not in sys.path:
    sys.path.insert(0, str(_PHASE10_DIR))
import p10config          # noqa: E402
import category as catlib  # noqa: E402

# Phase 11 — generated item sets are PROPOSED, not written. Kept out of
# phase8/draft.py deliberately: that module is a multi-turn wizard which
# intercepts every following turn, and a proposal must not (see
# phase11/schema_phase11.sql for the full reasoning).
_PHASE11_DIR = Path(__file__).resolve().parent.parent / "phase11"
if str(_PHASE11_DIR) not in sys.path:
    sys.path.insert(0, str(_PHASE11_DIR))
import proposal as proposallib  # noqa: E402

# Phase 12 — the need engine. Sits on Phase 6 the same way every other phase
# does, and is reached from exactly two places: the shared "no idea what that
# is" path (_unknown_thing) and the chitchat branch. It is additive at both:
# if it produces nothing, the pre-Phase-12 behaviour runs unchanged.
_PHASE12_DIR = Path(__file__).resolve().parent.parent / "phase12"
if str(_PHASE12_DIR) not in sys.path:
    sys.path.insert(0, str(_PHASE12_DIR))
import p12config          # noqa: E402,F401
import answer as answerlib  # noqa: E402

INTENTS = {
    "add_items", "remove_items", "build_cart", "occasion",
    "show_list", "clear_list", "browse_category", "chitchat",
}

SYSTEM = (
    "You label ONE message from a grocery shopper. Return STRICT JSON only, "
    "no prose, no markdown.\n"
    'Shape: {"intent": "<one intent>", "items": ["<phrase>", ...]}\n'
    "Intents:\n"
    "  add_items    - naming things to buy or put on the list\n"
    "  remove_items - taking something off the list\n"
    "  build_cart   - asking you to turn the list into a cart, or to pick "
    "products, or to fit a budget\n"
    "  occasion     - asking what is needed for a dish, event or situation\n"
    "  show_list    - asking what is on the list\n"
    "  clear_list   - asking to empty the list\n"
    "  browse_category - naming a SHOP SECTION or product category to see "
    "what is stocked in it, rather than one specific product\n"
    "  chitchat     - greetings, thanks, or anything else\n"
    "'items' holds the raw product phrases exactly as the shopper wrote them, "
    "lowercased. Do NOT translate, correct spelling, expand abbreviations, or "
    "add items the shopper did not name. Use [] when there are none."
)

USER_TEMPLATE = """Examples:
message: "add milk and 2 packets of atta"
{{"intent": "add_items", "items": ["milk", "atta"]}}
message: "doodh aur chawal chahiye"
{{"intent": "add_items", "items": ["doodh", "chawal"]}}
message: "build my cart under 800"
{{"intent": "build_cart", "items": []}}
message: "what do I need for rajma"
{{"intent": "occasion", "items": []}}
message: "take off the bread"
{{"intent": "remove_items", "items": ["bread"]}}
message: "kitchen items"
{{"intent": "browse_category", "items": ["kitchen items"]}}
message: "show me mens clothing"
{{"intent": "browse_category", "items": ["mens clothing"]}}
message: "what do you have in car accessories"
{{"intent": "browse_category", "items": ["car accessories"]}}
message: "add a toothbrush"
{{"intent": "add_items", "items": ["toothbrush"]}}
message: "hey there"
{{"intent": "chitchat", "items": []}}
{history}
Now label this message:
message: "{text}"
"""

# Deterministic classifier keywords. Ordered by specificity — the first match
# wins, so "clear my cart" reads as clear_list, not build_cart.
_RULES = [
    ("clear_list", r"\b(clear|empty|reset|wipe|delete all|start over)\b"),
    ("build_cart", r"\b(build|make|create|assemble|fill)\b.{0,16}\b(cart|basket|order)\b"
                   r"|\bcart\b.{0,16}\b(build|ready|now)\b|\bcheckout\b|\bbuy (it|them|all)\b"),
    ("show_list", r"\bwhat('| i)?s? (on|in) (my |the )?list\b|\bshow (me )?(my |the )?list\b"),
    ("remove_items", r"\b(remove|delete|take off|drop|don'?t need|no longer need)\b"),
    ("occasion", r"\bwhat do i need\b|\bwhat'?s needed\b|\bingredients? for\b"
                 r"|\bplanning (a|an)\b|\bmaking\b"),
    # Explicit browse phrasing only. A BARE category name ("crockery",
    # "kitchen items") has no keyword to match on and is deliberately left
    # to fall through to add_items — respond() promotes it to a browse if
    # nothing resolved as an item but the taxonomy recognises it as a
    # category. Guessing from word shape here would be inventing a rule the
    # taxonomy can answer for real.
    ("browse_category", r"\bshow me\b|\bbrowse\b|\bwhat'?s in\b"
                        r"|\bwhat do you have (in|for|under)\b"
                        r"|\b(section|aisle|category)\b"),
    ("chitchat", r"^\s*(hi|hey|hello|yo|thanks|thank you|ok|okay|cool|nice|bye)\b"),
]

_ADD_HINT = re.compile(r"\b(add|need|want|buy|get|chahiye|lena hai|put)\b", re.I)
_SPLIT = re.compile(r"\s*(?:,|;|\band\b|\baur\b|\bplus\b|&|\n)\s*", re.I)
_LEAD = re.compile(
    r"^\s*(?:please\s+)?(?:can you\s+|could you\s+)?"
    r"(?:add|put|get|buy|i\s+need|i\s+want|we\s+need|need|want)\s+", re.I)
_QTY = re.compile(
    r"^\s*\d+\s*(?:x|kg|g|gm|gms|ml|l|ltr|litre|liter|pkt|packets?|packs?|"
    r"bottles?|boxes?|dozen|pcs|pieces?)?\s+(?:of\s+)?", re.I)

# "remove all" / "remove all items" / "delete everything" — a request to
# remove EVERYTHING, not a request to remove an item literally named "all".
# Nothing in the taxonomy can ever be named "all", so whichever classifier
# produced that as the item phrase (Groq following "items exactly as the
# shopper wrote them" literally, or the deterministic fallback treating the
# whole message as one unstripped chunk) was always going to report it as
# unrecognised. Anchored to the FULL message (not a substring search) so
# "remove all the paneer" — a real single-item removal — is untouched.
# "what other things do you have" / "what do you sell" / "what categories
# do you have" — a genuine question ABOUT THE CATALOG, not idle chitchat.
# Answering it with a sales pivot (as the chitchat branch otherwise would)
# is exactly the "whatever I say, it sells me a pen" complaint this guards
# against: a meta-question about what's on offer deserves a real, factual
# answer — the actual L1 category list, read from the DB, not a product
# pitch.
_ASK_CATALOG_RE = re.compile(
    r"\bwhat\s+(else|other\s+things?|categories|stuff|products?)\s+"
    r"(do\s+you\s+(have|sell|stock|offer)|are\s+(available|there))\b"
    r"|\bwhat\s+do\s+you\s+(sell|stock|offer)\b"
    r"|\bwhat\s+(all\s+)?categories\b"
    r"|\bwhat\s+can\s+i\s+(buy|get|find)\s+here\b",
    re.I,
)

_REMOVE_ALL_RE = re.compile(
    r"^\s*(remove|delete|clear|empty)\s+"
    r"(all(\s+items?)?|everything(\s+(on|from)\s+(my|the)\s+list)?|"
    r"the\s+whole\s+list|it\s+all)\s*[.!]?\s*$",
    re.I,
)


@dataclass
class Turn:
    text: str
    intent: str
    intent_src: str
    payload: dict = field(default_factory=dict)


def _strip_item(phrase: str) -> str:
    p = _LEAD.sub("", phrase or "")
    p = _QTY.sub("", p)
    return " ".join(p.strip(" .,!?").split())


def classify_deterministic(text: str) -> tuple[str, list[str]]:
    """Full keyword classifier. The fallback when Groq is unavailable."""
    low = (text or "").strip().lower()
    if not low:
        return "chitchat", []

    for intent, pattern in _RULES:
        if re.search(pattern, low, re.I):
            if intent in ("remove_items",):
                return intent, _split_items(low)
            return intent, []

    # Anything naming things is an add. This is the common case, so it is the
    # default rather than a special case.
    items = _split_items(low)
    if items and (_ADD_HINT.search(low) or len(low.split()) <= 6):
        return "add_items", items
    return "chitchat", []


def _split_items(text: str) -> list[str]:
    out = []
    for chunk in _SPLIT.split(text or ""):
        c = _strip_item(chunk)
        if c and len(c) <= 40:
            out.append(c)
    return out


def classify(text: str, history: list[dict] | None = None) -> tuple[str, list[str], str]:
    """Returns (intent, item_phrases, source)."""
    # Every failure path lands in the same place: the deterministic
    # classifier. Quota exhaustion, a missing key, a network blip and a
    # malformed reply are all "the model did not help this turn", and chat
    # must keep working through all of them.
    try:
        p1config.add_parent_to_path()
        from phase0.llm.groq_client import GroqClient
        client = GroqClient()
        hist = ""
        if history:
            recent = history[-p6config.CHAT_CONTEXT_TURNS:]
            hist = "\nRecent conversation:\n" + "\n".join(
                f'  {h["role"]}: {h["text"]}' for h in recent) + "\n"
        content, _ = client.chat(
            [{"role": "system", "content": SYSTEM},
             {"role": "user", "content": USER_TEMPLATE.format(
                 history=hist, text=(text or "").replace('"', "'"))}],
            max_tokens=p6config.CHAT_MAX_TOKENS,
            temperature=p1config.GROQ_TEMPERATURE)
    except Exception:
        return (*classify_deterministic(text), "deterministic")

    m = re.search(r"\{.*\}", content or "", re.S)
    if not m:
        return (*classify_deterministic(text), "deterministic")
    try:
        data = json.loads(m.group(0))
    except Exception:
        return (*classify_deterministic(text), "deterministic")

    intent = str(data.get("intent") or "").strip()
    if intent not in INTENTS:
        # 6.2 — never trust a partial parse. An unknown label is a failed
        # classification, not a new intent.
        return (*classify_deterministic(text), "deterministic")

    raw = data.get("items")
    items = [_strip_item(str(x)) for x in raw] if isinstance(raw, list) else []
    items = [i for i in items if i and len(i) <= 40]
    return intent, items, "groq"


# ---------------------------------------------------------------------------
# actions — every one of these is deterministic
# ---------------------------------------------------------------------------

def _list_leaf_ids(conn, user_id: str) -> list[int]:
    """Delegates on purpose. A second copy of this query drifted out of sync
    with `cart.list_leaf_ids` the moment hand-picked categories had to be
    excluded from rebuilds — one definition, one behaviour."""
    return cartlib.list_leaf_ids(conn, user_id)


def _add(conn, user_id: str, phrases: list[str], embedder) -> dict:
    """Add what resolves. What does not resolve is ASKED about, not assumed.

    Silently filing an unrecognised phrase onto the list is a small decision
    made on the shopper's behalf, and it is the wrong default: half the time
    "snacks" is a word they'd rather drop than see sitting there unmatched.
    The unknowns come back as `unknown` and the surface offers Skip / Add
    beneath the reply — the choice is theirs, in one tap either way.
    """
    added, unknown = [], []
    for phrase in phrases:
        res = resolve(conn, phrase, embedder=embedder)
        if res.resolved:
            conn.execute(
                "INSERT INTO list_line (user_id, leaf_id, raw_text, source) "
                "VALUES (%s,%s,%s,'chat')", (user_id, res.leaf_id, phrase))
            added.append({"phrase": phrase, "leaf_id": res.leaf_id,
                          "leaf_name": res.leaf_name, "match": res.match_kind})
        else:
            unknown.append(phrase)
    return {"added": added, "unknown": unknown}


def _remove(conn, user_id: str, phrases: list[str], embedder) -> dict:
    removed, missing = [], []
    for phrase in phrases:
        res = resolve(conn, phrase, embedder=embedder)
        row = conn.execute(
            "DELETE FROM list_line WHERE ctid IN (SELECT ctid FROM list_line "
            "WHERE user_id = %s AND (leaf_id = %s OR lower(raw_text) = %s) "
            "LIMIT 1) RETURNING COALESCE(raw_text, '')",
            (user_id, res.leaf_id, normalise(phrase))).fetchone()
        (removed if row else missing).append(res.leaf_name or phrase)
    return {"removed": removed, "missing": missing}


def _build_cart(conn, user_id: str, budget_paise: int | None) -> dict:
    leaf_ids = _list_leaf_ids(conn, user_id)
    if not leaf_ids:
        return {"empty": True}
    # "build my cart" with no figure keeps the budget already in force —
    # otherwise a follow-up rebuild would silently discard the constraint the
    # shopper set a moment ago.
    if budget_paise is None:
        prior = conn.execute(
            "SELECT budget_paise FROM cart_state WHERE user_id = %s",
            (user_id,)).fetchone()
        budget_paise = prior[0] if prior else None
    built = cartlib.build(conn, leaf_ids, budget_paise,
                          cartlib.list_quantities(conn, user_id))
    cartlib.persist(conn, user_id, built)
    cartlib.remember_budget(conn, user_id, budget_paise)
    return {"cart": cartlib.to_json(built)}


# ---------------------------------------------------------------------------
# replies — composed from what happened, never from what was asked
# ---------------------------------------------------------------------------

def _reply_add(result: dict) -> str:
    added, unknown = result["added"], result["unknown"]
    bits = []
    if added:
        names = ", ".join(a["leaf_name"] for a in added)
        bits.append(f"Added {names} to your list.")
    if unknown:
        q = ", ".join(f'"{u}"' for u in unknown)
        # The question is asked in BUTTONS, not prose — the sentence only says
        # what happened, and the surface renders Skip / Add beneath it.
        bits.append(f"I don't recognise {q}.")
    return " ".join(bits) or "I couldn't make out an item there."


def _reply_cart(result: dict) -> str:
    if result.get("empty"):
        return ("Your list is empty, so there's nothing to build a cart from "
                "yet. Tell me what you need.")
    c = result["cart"]
    n = len(c["lines"])
    bits = [f"Built a cart of {n} item{'s' if n != 1 else ''}, "
            f"₹{c['total']}."]
    if c["budget"] is not None:
        bits.append(f"Budget was ₹{c['budget']}.")
    if c["downgrades"]:
        bits.append(
            f"I swapped {c['downgrades']} to a cheaper option in the same "
            f"category to fit — you still get every category you asked for.")
    dropped = [o for o in c["omitted"] if o["reason"] == "over_budget"]
    if dropped:
        names = ", ".join(o.get("leaf_name", "an item") for o in dropped)
        bits.append(f"I could not fit {names} — say the word and I'll raise "
                    f"the budget instead.")
    gone = [o for o in c["omitted"] if o["reason"] == "no_products"]
    if gone:
        bits.append(f"{len(gone)} item(s) have no stocked product, so they're "
                    f"still on the list but not in the cart.")
    bits.append("Every product is the highest-rated in its category. "
                "Ratings and prices are illustrative, not real.")
    return " ".join(bits)


CHITCHAT_FALLBACK = (
    "I build grocery lists and turn them into a cart. Tell me what you need — "
    "or name a dish and I'll work out the ingredients.")


def _reply_categories(conn) -> str:
    """A factual answer to a factual question. Deterministic, read straight
    from the catalogue — never the model's job to describe what exists,
    same as everywhere else in this app (D1)."""
    names = [r[0] for r in conn.execute(
        "SELECT DISTINCT l1 FROM leaf WHERE servable ORDER BY l1").fetchall()]
    if not names:
        return "I don't have anything stocked right now."
    return (f"Here's what I actually stock: {', '.join(names)}. "
            f"Ask me for anything in one of those and I'll try to help.")


_BROWSE_LEAD = re.compile(
    r"^\s*(?:please\s+)?(?:can you\s+|could you\s+)?"
    r"(?:show me|show|browse|what'?s in|what do you have (?:in|for|under)|"
    r"do you have|got any)\s+(?:the\s+|any\s+|some\s+)?", re.I)
_BROWSE_TAIL = re.compile(
    r"\s*(?:section|aisle|category|categories|range|collection)\s*[?.!]*\s*$", re.I)


def _browse_phrase(text: str, phrases: list[str]) -> str:
    """What the shopper actually named. Prefers the classifier's own
    extraction (same trust add_items already places in it), falling back to
    the message with the browse wrapper stripped."""
    if phrases:
        return phrases[0]
    return _BROWSE_TAIL.sub("", _BROWSE_LEAD.sub("", text or "")).strip(" .,!?")


def _browse_result(conn, user_id: str, cat) -> tuple[str, dict]:
    """A browsed category, as a short sentence plus a proposal.

    The names used to be comma-joined into the reply, eight of them
    followed by "and 22 more" — unreadable, and the 22 were unreachable.
    They now go in the tick list, which shows every one and lets each be
    refused individually. The model never authors any of this; it is read
    from the DB, same discipline as _reply_categories() (D1).

    A category with nothing in it is reported as empty rather than treated
    as unrecognised: "we don't stock that shelf yet" and "there is no such
    shelf" are different facts and a shopper deserves the accurate one.
    """
    where = (f"{cat.name} (under {cat.parent_l1})"
             if cat.level == "l2" and cat.parent_l1 else cat.name)
    base = {"outcome": "category", "level": cat.level,
            "category": cat.name, "match_kind": cat.match_kind}
    if cat.is_empty:
        proposallib.clear(conn, user_id)
        return (f"{where} is a section I know, but I have nothing stocked in "
                f"it yet. Name anything you want and I'll put it on your "
                f"list anyway.", {**base, "items": []})

    items = proposallib.store(
        conn, user_id, "category",
        [{"leaf_id": i, "leaf_name": n}
         for i, n in zip(cat.leaf_ids, cat.leaf_names)],
        title=f"In {where}")
    n = len(items)
    return (f"{where} has {n} thing{'' if n == 1 else 's'} — tick what you "
            f"want and I'll add just those.",
            {**base, "items": items,
             "proposal": {"kind": "category", "title": f"In {where}",
                          "items": items}})


def _reply_no_category(conn, phrase: str) -> str:
    """The honest refusal, used only after the live fallback has also come
    back empty. Names the nearest real sections so the answer is still
    useful — a dead end with directions beats a dead end, and beats a sales
    pivot at a shopper who asked a straight question."""
    near = catlib.nearest_categories(conn, phrase, limit=2)
    if not near:
        return (f"I don't stock {phrase} yet. Tell me the individual items "
                f"and I'll still put them on your list.")
    rows = conn.execute(
        "SELECT leaf_name FROM leaf WHERE l1 = %s AND servable "
        "AND NOT sensitive ORDER BY leaf_id LIMIT 3", (near[0],)).fetchall()
    egs = ", ".join(r[0] for r in rows)
    return (f"I don't stock {phrase} yet. The closest I have is {near[0]}"
            f"{f' — {egs}' if egs else ''}"
            f"{f', and {near[1]}' if len(near) > 1 else ''}. "
            f"Name any item you want and I'll add it regardless.")


def _unknown_thing(conn, user_id: str, phrase: str, embedder,
                   history: list[dict] | None = None,
                   full_text: str | None = None) -> tuple[str, dict]:
    """The shared "I have no idea what that is" path — RAG first, honest
    refusal second.

    Before Phase 10 this only existed inside the occasion branch, which is
    why the live fallback almost never ran: nothing a shopper typed about a
    CATEGORY ever classified as an occasion, so the one path that could ask
    the model for help was unreachable from it.

    Nothing about the fallback's own guarantees changes here — every
    candidate still goes back through resolve()'s taxonomy join and is
    dropped if it doesn't land (D14).

    Phase 11 removed this function's `add_to_list` flag. It existed so the
    occasion branch could auto-add while a browse only showed; now NOTHING
    auto-adds, so the asymmetry has nothing left to express. Model-proposed
    items were always the weakest thing in the app to be writing to
    someone's list unasked — they are unverified by construction (D6).
    """
    # Phase 12 FIRST. This is the path a situational message lands on — "I'm
    # hosting fifteen people tonight", "my phone keeps dying in the car" —
    # because none of them names a leaf or a category, so every deterministic
    # tier above has already failed.
    #
    # The need engine is strictly stronger than the Phase 7 fallback below it
    # for exactly this input: that one asks for a flat item list against the
    # raw phrase, this one decomposes the situation into needs first, searches
    # each need separately, and keeps the results grouped so one strong need
    # cannot flood the answer. But it is added IN FRONT rather than replacing
    # it — live_occasion_fallback still handles the case where the phrase does
    # name a coherent thing we simply have no curated list for, and a Groq
    # failure in one is not a failure in the other.
    # The need engine reads the WHOLE message; everything below reads the
    # extracted phrase. That split is deliberate. `phrase` has been through
    # _browse_phrase()/the classifier's item extraction, which is right for
    # naming what we don't stock ("I don't stock power tools yet") and wrong
    # for reasoning about a situation — "my phone keeps dying in the car"
    # reduces to "phone", and the car, the dying and the travelling are
    # exactly the parts a need engine needs.
    served = answerlib.answer_situation(
        conn, user_id, (full_text or phrase), history)
    if served is not None:
        return served

    fb = live_suggest.live_occasion_fallback(conn, phrase, embedder)
    if fb and fb.items:
        items = proposallib.store(
            conn, user_id, "live_fallback",
            [{"leaf_id": i.leaf_id, "leaf_name": i.leaf_name} for i in fb.items],
            title=f"AI-suggested for “{phrase}”")
        n = len(items)
        return (f"I don't have a curated list for {phrase}, but I found "
                f"{n} thing{'' if n == 1 else 's'} that might fit "
                f"(AI-suggested, unverified) — tick any you want.",
                {"outcome": "unresolved_live_fallback", "badge": fb.badge,
                 "items": items,
                 "proposal": {"kind": "live_fallback",
                              "title": f"AI-suggested for “{phrase}”",
                              "items": items}})
    proposallib.clear(conn, user_id)
    return _reply_no_category(conn, phrase), {"outcome": "unresolved_honest"}


def _phrase_chitchat(text: str, history) -> str:
    """The ONLY sentence the model is allowed to author, and it is bounded.

    No action was taken, so there is no ACTION to get wrong. But "no action"
    was never the same as "no fact": asked to explain quantum entanglement,
    the model happily explained quantum entanglement — a confident,
    unverifiable, unsourced claim shipped to a shopper by a grocery app.
    That is the §19 failure, and the no-digit rule does not catch it because
    most fabrications contain no numerals.

    So the refusal is now instructed explicitly AND the model is told what to
    do instead, which is the part that makes it stick: an instruction to
    withhold with no alternative tends to get ignored.

    The digit rule stays. It is structural rather than instructed, and it
    still blocks the one class of fabrication that always needs a numeral —
    an invented price, count, or release date.
    """
    try:
        p1config.add_parent_to_path()
        from phase0.llm.groq_client import GroqClient
        client = GroqClient()
        content, _ = client.chat(
            [{"role": "system", "content":
              "You are a grocery list assistant. Reply in ONE short friendly "
              "sentence, under 140 characters. Never use digits or numerals. "
              "Never claim to have added, removed or bought anything. Never "
              "name a specific product or price. Plain text only.\n"
              "You are NOT a general-knowledge source. If they asked you to "
              "explain something, or asked about news, a score, a release "
              "date, a fact or any topic outside shopping: do NOT answer it "
              "and do NOT state any fact about it. Say warmly that it is "
              "outside what you can help with, and offer to help with their "
              "list instead."},
             {"role": "user", "content": (text or "")[:200]}],
            max_tokens=80, temperature=p1config.GROQ_TEMPERATURE)
    except Exception:
        return CHITCHAT_FALLBACK
    line = " ".join((content or "").strip().split())
    if not line or len(line) > 200 or re.search(r"\d", line):
        return CHITCHAT_FALLBACK
    return line.strip('"')


# ---------------------------------------------------------------------------
# the entry point
# ---------------------------------------------------------------------------

def history(conn, user_id: str, limit: int = 40) -> list[dict]:
    rows = conn.execute(
        "SELECT role, text, intent, intent_src, payload FROM chat_turn "
        "WHERE user_id = %s ORDER BY turn_id DESC LIMIT %s",
        (user_id, limit)).fetchall()
    return [{"role": r[0], "text": r[1], "intent": r[2], "intent_src": r[3],
             "payload": r[4]} for r in reversed(rows)]


def _log(conn, user_id, role, text, intent=None, src=None, payload=None):
    conn.execute(
        "INSERT INTO chat_turn (user_id, role, text, intent, intent_src, payload) "
        "VALUES (%s,%s,%s,%s,%s,%s)",
        (user_id, role, text, intent, src, json.dumps(payload) if payload else None))


def respond(conn, user_id: str, text: str, embedder=None) -> dict:
    """One user message in, one assistant reply out, plus what changed."""
    text = (text or "").strip()
    if not text:
        return {"reply": "Say something and I'll get started.", "intent": "chitchat"}

    prior = history(conn, user_id)
    _log(conn, user_id, "user", text)

    # Phase 8 — a pending clarify-then-draft wizard takes every turn until
    # it either completes (draft moves to awaiting_selection and beyond) or
    # abandons (the shopper clearly moved on). Checked BEFORE classify() —
    # "20" or "under 500" mean something completely different mid-wizard
    # than they would to the general classifier.
    draft_result = draftlib.handle_draft_turn(conn, user_id, text, embedder)
    if draft_result is not None:
        _log(conn, user_id, "assistant", draft_result["reply"], draft_result["intent"],
             draft_result["intent_src"], draft_result["payload"])
        return draft_result

    # Budget is parsed deterministically, always, whatever the intent. The
    # model never reads a number (3.4 — ask, never infer).
    budget = parse_budget(text)
    intent, phrases, src = classify(text, prior)

    # A message that states a budget AND nothing else is a cart instruction —
    # "make it 900" only makes sense as "rebuild within 900".
    if budget.rupees and intent == "chitchat":
        intent = "build_cart"

    # "remove all" is "clear the list", not "remove an item named all" — see
    # _REMOVE_ALL_RE above. Overridden here, after classification, so it
    # catches the phrase regardless of which classifier (Groq or
    # deterministic) produced the intent.
    if intent in ("remove_items", "clear_list") and _REMOVE_ALL_RE.match(text):
        intent = "clear_list"

    payload: dict = {}

    if _ASK_CATALOG_RE.search(text):
        # A question ABOUT the catalog gets a factual answer, not a pivot and
        # not a single-category browse. Checked BEFORE intent dispatch
        # because "what do you sell" also matches the browse pattern, and
        # the meta-question is the more specific reading of it.
        intent = "browse_category"
        reply = _reply_categories(conn)

    elif intent == "browse_category":
        phrase = _browse_phrase(text, phrases)
        cat = catlib.resolve_category(conn, phrase)
        if cat:
            reply, payload = _browse_result(conn, user_id, cat)
        else:
            reply, payload = _unknown_thing(conn, user_id, phrase, embedder,
                                            prior, text)

    elif intent == "add_items":
        if not phrases:
            phrases = _split_items(text)
        payload = _add(conn, user_id, phrases, embedder)

        # NOTHING resolved as an item — before assuming the shopper typed a
        # product we don't stock, check whether they named a SECTION. A bare
        # "crockery" has no keyword for the classifier to catch, so this is
        # where it gets caught: not by guessing from word shape, but by
        # asking the taxonomy, which either knows the category or doesn't.
        if not payload["added"]:
            phrase = _browse_phrase(text, phrases)
            cat = catlib.resolve_category(conn, phrase)
            if cat:
                intent = "browse_category"
                reply, payload = _browse_result(conn, user_id, cat)
            else:
                reply, payload = _unknown_thing(conn, user_id, phrase,
                                                embedder, prior, text)
            _log(conn, user_id, "assistant", reply, intent, src, payload)
            return {"reply": reply, "intent": intent, "intent_src": src,
                    "payload": payload}

        reply = _reply_add(payload)
        if payload["added"] and cartlib.rebuild_if_exists(conn, user_id):
            reply += " I've updated your cart to match."

    elif intent == "remove_items":
        if not phrases:
            phrases = _split_items(text)
        payload = _remove(conn, user_id, phrases, embedder)
        parts = []
        if payload["removed"]:
            parts.append(f"Removed {', '.join(payload['removed'])}.")
        if payload["missing"]:
            parts.append(f"{', '.join(payload['missing'])} wasn't on the list.")
        reply = " ".join(parts) or "Nothing to remove."
        if payload["removed"] and cartlib.rebuild_if_exists(conn, user_id):
            reply += " Cart updated to match."

    elif intent == "build_cart":
        payload = _build_cart(conn, user_id, budget.paise)
        reply = _reply_cart(payload)

    elif intent == "occasion":
        a = engine.assemble(conn, user_id, text, embedder=embedder)
        if a.outcome == "unresolved" and phrases:
            # Groq's item-extraction already runs on every message, and it
            # is often better at isolating the actual subject than any
            # wrapper regex can be — e.g. "i want to create a pc setup,
            # what do you have to help me out" -> phrases=["pc setup"]. The
            # taxonomy join in resolve_occasion() still makes every
            # decision; this only changes what STRING it's asked to match,
            # exactly like add_items already trusts the same extraction.
            # Never widens what can match -- if the retry also comes back
            # unresolved, the original honest outcome is kept.
            retry = engine.assemble(conn, user_id, " ".join(phrases), embedder=embedder)
            if retry.outcome != "unresolved":
                a = retry

        if a.outcome == "ok" and a.occasion and a.occasion.ask_budget:
            # Phase 8 — this occasion asks clarifying questions before
            # anything is generated, instead of today's instant auto-add.
            # Nothing from `a` (its items, its one gap suggestion) is used
            # below; the draft wizard rebuilds its own list from
            # engine.build_draft() once budget/quantity are known. A budget
            # already stated in THIS message (e.g. "...under 2000") is
            # passed straight through so the wizard doesn't re-ask it.
            # Falls through to the shared logging tail below, same as
            # every other branch -- no early return.
            draft_start = draftlib.start_draft(
                conn, user_id, a.occasion,
                initial_budget_paise=a.budget.paise
                if a.budget and a.budget.stated else None)
            intent, src = draft_start["intent"], draft_start["intent_src"]
            reply, payload = draft_start["reply"], draft_start["payload"]
            _log(conn, user_id, "assistant", reply, intent, src, payload)
            return {"reply": reply, "intent": intent, "intent_src": src,
                    "payload": payload}

        payload = {"outcome": a.outcome,
                   "items": [{"leaf_id": i.leaf_id, "leaf_name": i.leaf_name}
                             for i in (a.items or [])]}
        if a.outcome == "ok" and a.items:
            # Phase 11 — PROPOSED, not written. This used to insert every
            # item and then announce it ("I've put them on your list"),
            # which made deleting rows the shopper's only correction. The
            # names also used to be listed here, six of them followed by
            # "and 10 more"; they now live in the tick list, where they can
            # all be seen and individually refused.
            what = (a.occasion.canonical_name.lower()
                    if a.occasion else "that")
            items = proposallib.store(
                conn, user_id, "occasion",
                [{"leaf_id": i.leaf_id, "leaf_name": i.leaf_name}
                 for i in a.items],
                title=f"For {what}")
            payload["proposal"] = {"kind": "occasion", "title": f"For {what}",
                                   "items": items}
            n = len(items)
            reply = (f"For {what} you'll want {n} thing{'' if n == 1 else 's'} "
                     f"— tick the ones you need and I'll add just those.")
            if a.suggestion:
                # Still the CACHED line — §3's "no Groq in the suggestion
                # path" survives the chat layer. Only intent classification
                # is live.
                reply += " " + get_copy(conn, a.suggestion.leaf_id,
                                        a.suggestion.leaf_name,
                                        a.suggestion.reason_code)
        elif a.outcome == "ask_budget":
            reply = ("I spotted a budget but couldn't read the amount — "
                     "what's the figure?")
        elif a.outcome == "unserved":
            reply = ("I know that one, but my list for it isn't complete "
                     "enough to be useful yet, so I'd rather not guess.")
        else:
            # Every deterministic tier (exact/alias/wrapper-strip) already
            # failed. Same shared RAG-then-honest-refusal path every other
            # "no idea what that is" branch now uses — the live call is
            # still re-validated through resolve() before anything from it
            # is shown, and is still never written to occasion/occasion_leaf
            # (D14, phase7/live_suggest.py).
            #
            # `full_text` is the UNSTRIPPED original, not
            # engine.strip_budget(text) again. budget.strip_budget() deletes
            # every bare number and the literal word "for" — right for
            # isolating an occasion NAME ("rajma for 4 people" -> "rajma"),
            # wrong for the need engine, which needs "8" in "hosting 8
            # friends" and "for" in "trip for three days" to understand the
            # situation. Found by reading need_plan_log mid-eval: "I'm going
            # on a trip for three days" was reaching needs.py as "I'm going
            # on a trip three days" — still usable, but a needless, silent
            # information loss with no reason to accept it.
            reply, payload = _unknown_thing(
                conn, user_id, engine.strip_budget(text), embedder,
                prior, text)

    elif intent == "show_list":
        rows = conn.execute(
            "SELECT COALESCE(l.leaf_name, ll.raw_text) FROM list_line ll "
            "LEFT JOIN leaf l USING (leaf_id) WHERE ll.user_id = %s "
            "ORDER BY ll.line_id", (user_id,)).fetchall()
        names = [r[0] for r in rows]
        payload = {"count": len(names)}
        reply = (f"You've got {len(names)} on the list: {', '.join(names)}."
                 if names else "Your list is empty right now.")

    elif intent == "clear_list":
        for t in ("list_line", "cart_line", "cart_omission", "cart_state",
                  "list_proposal"):
            conn.execute(f"DELETE FROM {t} WHERE user_id = %s", (user_id,))
        reply = "Cleared. Fresh list, and the cart with it."

    else:
        # OFF-TOPIC. Three tiers, and the last one sells nothing. The order
        # is not the obvious one, because pick_pivot's two deterministic
        # tiers are not equally safe to run early.
        #
        #   1. detect_greeting_mismatch -> pick_pivot(allow_blind=False).
        #      A time-of-day greeting slip ("good evening" at 9am) is a pure
        #      clock comparison — no model, no query — and specific enough
        #      that it should always win. Checked first and ONLY for this.
        #
        #   2. phase12/associate.py. Derive the theme and entities from what
        #      was actually said, search the REAL catalogue for them, and
        #      pitch only if something clears the relevance gate. This is
        #      what finds Spider-Man merchandise for a Spider-Man question,
        #      routes a shopping situation to the need engine, and stays
        #      silent about a physics question.
        #
        #   3. pick_pivot(allow_blind=False) again, now reaching its OTHER
        #      tier, `_topic_pick` — a single word of the message matched
        #      against authored synonyms. This has to run AFTER association,
        #      not before: "my phone keeps dying while I'm travelling"
        #      matches the word "phone" and pitches a Fandom phone case. The
        #      message is a charging problem; the word match found a novelty
        #      item. Running association first sends it to the need engine
        #      (relevance 0.7, a real problem) and the word match never sees
        #      it. `_topic_pick` earns its place as the no-model
        #      degradation: if Groq is unavailable, association returns None
        #      and a literal product word in the message beats nothing.
        #
        #   4. a plain conversational reply, with no product in it at all —
        #      a normal outcome, not a failure. §16: relevance beats
        #      selling, and there is deliberately no universal fallback
        #      product (`allow_blind=False` is what removes it — see
        #      phase7/pivot.py:pick_pivot).
        #
        # `allow_blind=False` in BOTH calls is what stops this from ever
        # reaching the occasion-gap ranking or the seeded-evergreen rotation
        # — neither of which has ever read the message, and both of which
        # were the actual source of "whatever I say, it tries to sell me a
        # pen."
        pivot = (pivotlib.pick_pivot(conn, user_id, text, allow_blind=False)
                 if pivotlib.detect_greeting_mismatch(text) else None)
        if not pivot:
            assoc = answerlib.answer_offtopic(conn, user_id, text, prior)
            if assoc is not None:
                reply, payload = assoc
                _log(conn, user_id, "assistant", reply, intent, src, payload)
                return {"reply": reply, "intent": intent, "intent_src": src,
                        "payload": payload}
            pivot = pivotlib.pick_pivot(conn, user_id, text, allow_blind=False)
        if pivot:
            reply, src = pivotlib.phrase_pivot_safe(text, pivot)
            conn.execute(
                "INSERT INTO pivot_log (user_id, leaf_id, l1, reason_code, "
                "copy_source) VALUES (%s,%s,%s,%s,%s)",
                (user_id, pivot.leaf_id, pivot.l1, pivot.reason_code, src))
            payload = {"pivot_leaf_id": pivot.leaf_id,
                      "pivot_leaf_name": pivot.leaf_name,
                      "pivot_reason_code": pivot.reason_code,
                      "pivot_source": src}
        else:
            reply = _phrase_chitchat(text, prior)

    _log(conn, user_id, "assistant", reply, intent, src, payload)
    return {"reply": reply, "intent": intent, "intent_src": src,
            "payload": payload}
