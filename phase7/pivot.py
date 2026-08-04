"""Phase 7 Part B — the playful sales-pivot persona.

Off-topic chitchat used to get one flat sentence (chat.py's
CHITCHAT_FALLBACK). This picks ONE product to pitch — deterministically, in
code, never by the model — and lets the model phrase a short, playful line
around it. The model is structurally forbidden from answering the user's
actual question and from naming any product but the one it was handed. See
D14 and vault/05-decisions.md D1/D5.
"""

from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass
from datetime import date, datetime

import p7config
import p3config
import config as p1config
from engine import _quota_blocked
import engine
import cart as cartlib


@dataclass
class PivotChoice:
    leaf_id: int
    leaf_name: str
    l1: str
    l2: str
    reason_code: str          # catalog_gap | seeded_evergreen | topic_match
    context_note: str = ""    # optional extra instruction folded into the prompt


PIVOT_SYSTEM = (
    "You are a playful shopping assistant. The user asked something you "
    "cannot help with directly. In ONE short, playful sentence (under 160 "
    "characters): acknowledge you can't help with that topic, then pivot to "
    "the ONE product named below. You may ONLY reference that product -- "
    "never invent or name any other product, brand, or category. You are "
    "not a general-knowledge source: never state a fact, date, name, or "
    "detail about the user's actual question -- acknowledge it playfully "
    "and move on, don't answer it. Never use digits or numerals. Plain "
    "text only. If a NOTE is given below, follow it before writing your line."
)

PIVOT_TEMPLATES = {
    "catalog_gap": "Not my department -- but speaking of what you need, have you looked at {leaf}?",
    "seeded_evergreen": "Can't help with that one, but here's something worth a look: {leaf}.",
    "topic_match": "Not quite my department, but speaking of that -- {leaf} might be worth a look.",
}

# ---------------------------------------------------------------------------
# content awareness -- does the message itself say something recognisable?
# ---------------------------------------------------------------------------

# A greeting that doesn't match the server clock is the clearest possible
# signal that a customer would notice "the assistant isn't really paying
# attention". Deterministic: reads the clock, never asks a model what time
# it is (D1 -- the model corrects the user, it does not decide the fact).
_GREETING_PERIODS = {
    "good morning": range(5, 12),
    "good afternoon": range(12, 17),
    "good evening": range(17, 21),
}


def _period_for(hour: int) -> str:
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 21:
        return "evening"
    return "night"


def detect_greeting_mismatch(text: str) -> tuple[str, str] | None:
    """Returns (greeting said, actual period) if the user's greeting
    doesn't match the current server hour, else None."""
    low = (text or "").strip().lower()
    now_hour = datetime.now().hour
    actual = _period_for(now_hour)
    for greeting, hours in _GREETING_PERIODS.items():
        if greeting in low and now_hour not in hours:
            return greeting, actual
    return None


def _watch_pick(conn) -> PivotChoice | None:
    row = conn.execute(
        "SELECT leaf_id, leaf_name, l1, l2 FROM leaf "
        "WHERE leaf_name = 'Wristwatch' AND servable AND NOT sensitive "
        "LIMIT 1").fetchone()
    if not row:
        return None
    return PivotChoice(row[0], row[1], row[2], row[3], "topic_match")


# Common filler that would otherwise waste a resolve() call on every message
# -- not a correctness guard (resolve()'s own exact/synonym tiers already
# will not match these), just cheap pruning.
_STOPWORDS = frozenset({
    "the", "a", "an", "is", "are", "was", "were", "am", "i", "you", "he",
    "she", "it", "we", "they", "do", "does", "did", "have", "has", "had",
    "will", "would", "can", "could", "should", "what", "when", "where",
    "why", "how", "and", "or", "not", "to", "of", "in", "on", "for", "with",
    "that", "this", "good", "hey", "hello", "thanks", "thank", "okay",
    "cool", "nice", "bye", "your", "my", "me", "about", "new",
})
_WORD_RE = re.compile(r"[a-z']+")


def _topic_pick(conn, text: str) -> PivotChoice | None:
    """Does the message itself name something real? Checked against the
    SAME taxonomy the resolver uses -- but stricter: only a leaf whose
    AUTHORED synonyms literally contain the word counts, no fuzzy tiers.
    D3/D13 already proved trigram/embedding invent matches for words that
    were never meant to name a product; a pivot line is lower-stakes than
    an add-to-list, but not so low-stakes that it's worth reopening that
    failure mode. Longer, more specific words are tried first implicitly
    by requiring len>=4."""
    words = [w for w in _WORD_RE.findall((text or "").lower())
             if len(w) >= 4 and w not in _STOPWORDS]
    for w in words:
        row = conn.execute(
            """
            SELECT l.leaf_id, l.leaf_name, l.l1, l.l2
            FROM leaf l, unnest(l.synonyms) s
            WHERE NOT l.sensitive AND l.servable
              AND %s = ANY(string_to_array(lower(s), ' '))
            ORDER BY l.leaf_id LIMIT 1
            """, (w,)).fetchone()
        if row:
            return PivotChoice(row[0], row[1], row[2], row[3], "topic_match")
    return None

_HAS_DIGIT = re.compile(r"\d")


def validate_pivot(text: str, leaf_name: str) -> str | None:
    """Same shape as copy_layer.validate(): structural, not instructed.

    The digit rule is load-bearing here specifically because it also blocks
    the one class of fabrication this feature is most exposed to — a real
    date ("it releases in <year>") cannot be stated without a digit.
    """
    if not text:
        return None
    t = " ".join(text.strip().split()).strip('"')
    if not t or len(t) > p7config.PIVOT_MAX_CHARS:
        return None
    if _HAS_DIGIT.search(t):
        return None
    if leaf_name.lower() not in t.lower():
        return None
    return t


def _catalog_gap_pick(conn, owned_leaf_ids: set[int], user_id: str) -> PivotChoice | None:
    """Scored by occasion strength, novelty and cost — and de-duplicated
    against what this user has already been shown today, exactly as
    _seeded_evergreen_pick() below does. Without that exclusion the top of
    a deterministic ranking is pitched on every single chitchat turn
    forever, which reads as the bot having one product it wants to sell
    rather than as a stable ranking."""
    rows = conn.execute(
        """
        SELECT l.leaf_id, l.leaf_name, l.l1, l.l2,
               avg(ol.strength) AS strength, l.consideration_cost
        FROM occasion_leaf ol
        JOIN leaf l USING (leaf_id)
        WHERE ol.status IN ('auto_accept', 'human_confirmed')
          AND NOT l.sensitive
          AND NOT l.ubiquitous
          AND l.servable
          AND NOT (l.leaf_id = ANY(%s))
        GROUP BY l.leaf_id, l.leaf_name, l.l1, l.l2, l.consideration_cost
        """, (sorted(owned_leaf_ids) or [-1],)).fetchall()
    if not rows:
        return None

    owned_l1 = {r[0] for r in conn.execute(
        "SELECT DISTINCT l1 FROM leaf WHERE leaf_id = ANY(%s)",
        (sorted(owned_leaf_ids) or [-1],)).fetchall()}

    # Novelty bonus reused verbatim from Phase 3 (phase3/config.py) rather
    # than inventing a second constant for the same idea.
    scored = []
    for leaf_id, leaf_name, l1, l2, strength, cost in rows:
        novelty = 1.0 if l1 in owned_l1 else p3config.NOVELTY_BONUS
        score = (float(strength) * novelty) / (cost or 1)
        scored.append((score, leaf_id, leaf_name, l1, l2))
    scored.sort(key=lambda t: (-t[0], t[2]))

    shown_today = {r[0] for r in conn.execute(
        "SELECT DISTINCT leaf_id FROM pivot_log WHERE user_id = %s "
        "AND reason_code = 'catalog_gap' AND shown_at::date = current_date",
        (user_id,)).fetchall()}

    # Two passes rather than one: skipping what was already shown is
    # preferred, not mandatory. Once every candidate has been used up the
    # ranking simply resumes from the top — a repeat is better than no
    # pivot at all, same `or rows` reasoning as _seeded_evergreen_pick().
    for exclude_seen in (True, False):
        for score, leaf_id, leaf_name, l1, l2 in scored:
            if exclude_seen and leaf_id in shown_today:
                continue
            if l1 in owned_l1 and _quota_blocked(conn, user_id, l1):
                continue
            return PivotChoice(leaf_id, leaf_name, l1, l2, "catalog_gap")
    return None


def _seeded_evergreen_pick(conn, user_id: str) -> PivotChoice | None:
    """No ownership signal yet (new persona, empty list), and no content
    signal in the message either. Deterministic per user per day — same
    seed-determinism pattern already verified at /api/slots (phase4/app.py,
    4.2) — but stable does not mean frozen: a persona asking three content-
    free chitchat questions in a row got the identical product three times,
    which reads as the bot being stuck rather than as reproducible. Whatever
    was already shown to this user TODAY is excluded first, so a session of
    generic chitchat rotates through the pool instead of repeating; only
    once every eligible leaf has been shown does a repeat become possible
    again (`or rows` below), which is still better than the pool being
    empty."""
    rows = conn.execute(
        """
        SELECT leaf_id, leaf_name, l1, l2 FROM leaf
        WHERE l1 = ANY(%s) AND NOT sensitive AND NOT ubiquitous
          AND servable AND consideration_cost <= 2
        ORDER BY leaf_id
        """, (list(p7config.EVERGREEN_L1S),)).fetchall()
    if not rows:
        return None
    shown_today = {r[0] for r in conn.execute(
        "SELECT DISTINCT leaf_id FROM pivot_log WHERE user_id = %s "
        "AND reason_code = 'seeded_evergreen' AND shown_at::date = current_date",
        (user_id,)).fetchall()}
    candidates = [r for r in rows if r[0] not in shown_today] or rows
    seed = int(hashlib.sha256(
        f"{user_id}:{date.today().isoformat()}".encode()).hexdigest()[:8], 16)
    leaf_id, leaf_name, l1, l2 = random.Random(seed).choice(candidates)
    return PivotChoice(leaf_id, leaf_name, l1, l2, "seeded_evergreen")


def pick_pivot(conn, user_id: str, text: str = "",
               allow_blind: bool = True) -> PivotChoice | None:
    """Deterministic 'what to pitch right now'. No model involved.

    Priority: understanding what was actually typed always outranks a
    rotation. (1) a greeting/time-of-day slip is the clearest possible
    signal the assistant should react to specifically; (2) a real
    word from the message that resolves through the taxonomy beats picking
    blind; (3) occasion-gap scoring for a persona with ownership history;
    (4) a seeded fallback for a persona with no signal at all.

    `allow_blind=False` stops after (2) — the two tiers that are DERIVED FROM
    THE MESSAGE — and returns None instead of falling through to (3) or (4).

    Phase 12 calls it that way, and this is the fix for the complaint that the
    assistant answers anything with a product pitch. Tiers 3 and 4 are blind
    by construction: `_catalog_gap_pick` ranks by occasion strength and
    novelty, `_seeded_evergreen_pick` picks from five hardcoded L1s on a
    per-user seed. Neither has ever read the message, so for any topic tier 2
    misses — which is most topics, since it needs a literal word match against
    authored synonyms — the pitch was unrelated to what was said. That is the
    ball-pen behaviour, and it was structural rather than a tuning problem.

    Chat now routes past those two into phase12/associate.py, which derives
    the association from the topic and grounds it in the catalogue before
    anything is pitched. Both functions are kept: they are still correct as
    what they are (a novelty-ranked suggestion and a stable rotation), they
    are still exercised by phase7/verify_phase7.py, and `_catalog_gap_pick`
    remains the right mechanism for a NEW-CATEGORY nudge in the list flow —
    which is the project's actual problem statement. What changed is only
    that neither is allowed to answer an off-topic question any more.
    """
    mismatch = detect_greeting_mismatch(text)
    if mismatch:
        said, actual = mismatch
        choice = _watch_pick(conn)
        if choice:
            choice.context_note = (
                f'The user said "{said}" but it is actually {actual} right '
                f"now — gently correct them (say what time of day it "
                f"actually is) before pivoting to the product.")
            return choice

    topic = _topic_pick(conn, text)
    if topic:
        return topic

    if not allow_blind:
        return None

    owned = engine.user_history(conn, user_id) | set(cartlib.list_leaf_ids(conn, user_id))
    if owned:
        choice = _catalog_gap_pick(conn, owned, user_id)
        if choice:
            return choice
    return _seeded_evergreen_pick(conn, user_id)


def phrase_pivot(client, text: str, pivot: PivotChoice) -> str | None:
    """ONE bounded Groq call, structurally restricted to the one product
    already chosen. Returns validated text, or None on any failure."""
    user_content = (
        f'User said: "{(text or "")[:200]}"\n'
        f'PRODUCT (the only one you may mention): '
        f'{pivot.leaf_name} ({pivot.l1})')
    if pivot.context_note:
        user_content += f"\nNOTE: {pivot.context_note}"
    content, _ = client.chat(
        [{"role": "system", "content": PIVOT_SYSTEM},
         {"role": "user", "content": user_content}],
        max_tokens=p7config.PIVOT_MAX_TOKENS,
        temperature=p1config.GROQ_TEMPERATURE)
    return validate_pivot(content, pivot.leaf_name)


def phrase_pivot_safe(text: str, pivot: PivotChoice) -> tuple[str, str]:
    """Never ships an unvalidated line — same fallback discipline as
    chat.py's _phrase_chitchat(). Returns (line, source)."""
    try:
        p1config.add_parent_to_path()
        from phase0.llm.groq_client import GroqClient
        client = GroqClient()
        line = phrase_pivot(client, text, pivot)
        if line:
            return line, "groq"
    except Exception:
        pass
    return PIVOT_TEMPLATES[pivot.reason_code].format(leaf=pivot.leaf_name), "template"
