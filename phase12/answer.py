"""Phase 12 stage 4 — composing the reply, and logging every stage.

The reply is written HERE, from what retrieval actually returned — the same
rule chat.py already keeps (a sentence is generated from the rows, not from
the model's belief about them). The need engine's own words never reach the
screen except as short group labels, and even those are attached to items that
survived the taxonomy join.

WHY THE ITEMS ARE NOT LISTED IN THE PROSE
-----------------------------------------
Phase 11 moved proposed item names out of sentences and into a tick list, so
every one can be seen and refused individually. Phase 12 produces more items
than any earlier path, which makes that more important rather than less: a
sentence naming eleven things is unreadable and the eleventh is unreachable.
So the reply says what was covered, and the picker says what they are (§29 —
organised, not a database dump).
"""

from __future__ import annotations

import json

import p12config
import needs
import retrieve
import associate as associatelib
import config as p1config

import proposal as proposallib


# ---------------------------------------------------------------------------
# logging — §27
# ---------------------------------------------------------------------------

def log_plan(conn, user_id: str, plan, result, outcome: str) -> None:
    """One row holding every stage of the turn.

    Wrapped in its own try/except: observability must never be the reason a
    shopper's turn fails. A missing log row is a debugging inconvenience; a
    500 because logging broke is a bug in the product.
    """
    if not p12config.LOG_PLANS:
        return
    try:
        conn.execute(
            """
            INSERT INTO need_plan_log
                (user_id, query, intent_type, plan_source, context,
                 commerce_relevance, need_groups, retrieval, final_leaf_ids,
                 outcome, ms)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (user_id, plan.query, plan.intent_type, plan.source,
             json.dumps(plan.context),
             plan.commerce_relevance,
             json.dumps([g.as_dict() for g in plan.need_groups]),
             json.dumps(result.as_dict() if result else None),
             result.leaf_ids if result else [],
             outcome, plan.ms))
    except Exception:
        pass


# ---------------------------------------------------------------------------
# situational answers
# ---------------------------------------------------------------------------

def _headline(plan) -> str:
    """What the assistant understood, in the shopper's own terms.

    Built from `context`, which is constrained to short scalars the shopper
    actually said (needs._clean_context). Nothing is inferred into it, so this
    sentence cannot claim they told us something they didn't — which is the
    same reason cart replies are composed from rows rather than from intent.
    """
    c = plan.context or {}
    occasion = c.get("occasion") or c.get("dish") or c.get("activity")
    who = c.get("people")
    when = c.get("when")

    if occasion:
        bits = [f"For {occasion}"]
        if who:
            bits.append(f"for {who}")
        if when:
            bits.append(when)
        return " ".join(bits)
    if plan.intent_type == "problem_solving":
        return "For that"
    return "For that"


def _unmet_essentials(plan, result) -> list[str]:
    """Essential needs that retrieval could not serve.

    Named in the reply rather than silently dropped. §20/§21: a need with no
    stocked answer must not turn into an imaginary product, but staying quiet
    about it is its own dishonesty — someone asking about mosquitoes while
    studying should be told we have no repellent, not handed coffee and left
    to infer it.
    """
    served = {g.need for g in result.groups}
    return [g.need for g in plan.need_groups
            if g.priority == "essential" and g.need not in served]


def answer_situation(conn, user_id: str, text: str,
                     history: list[dict] | None = None,
                     plan=None) -> tuple[str, dict] | None:
    """Full pipeline for a situational request.

    Returns (reply, payload), or None when nothing cleared the floor — the
    caller then falls through to whatever it would have done before Phase 12
    existed. Returning None rather than a weak answer is the contract that
    keeps §21 true.
    """
    if plan is None:
        plan = needs.build_plan(text, history,
                                catalogue_hint=retrieve.catalogue_hint(conn))
    if plan.is_empty:
        log_plan(conn, user_id, plan, None, "no_plan")
        return None

    result = retrieve.retrieve_for_plan(conn, plan)
    if result.is_empty:
        log_plan(conn, user_id, plan, result, "nothing_relevant")
        return None

    items = []
    for g in result.groups:
        for h in g.hits:
            items.append({"leaf_id": h.leaf_id, "leaf_name": h.leaf_name,
                          "l1": h.l1, "l2": h.l2,
                          "need": g.need, "priority": g.priority})

    title = _headline(plan)
    stored = proposallib.store(conn, user_id, "need_plan", items, title=title)
    if not stored:
        log_plan(conn, user_id, plan, result, "nothing_relevant")
        return None

    needs_covered = [g.need for g in result.groups]
    n = len(stored)
    if len(needs_covered) == 1:
        body = (f"{title}, I'd look at {needs_covered[0]} — "
                f"{n} thing{'' if n == 1 else 's'} below.")
    else:
        listed = ", ".join(needs_covered[:-1]) + f" and {needs_covered[-1]}"
        body = (f"{title}, I'd cover {listed}. That's "
                f"{n} thing{'' if n == 1 else 's'} — tick what you want.")

    unmet = _unmet_essentials(plan, result)
    if unmet:
        # Named explicitly, and named as OURS to lack rather than as the
        # shopper's mistake.
        body += (f" I don't stock anything for {', '.join(unmet[:2])}, "
                 f"so that part isn't covered.")

    log_plan(conn, user_id, plan, result, "served")
    return body, {
        "outcome": "need_plan",
        "intent_type": plan.intent_type,
        "context": plan.context,
        "items": stored,
        "unmet_needs": unmet,
        "proposal": {"kind": "need_plan", "title": title, "items": stored},
    }


# ---------------------------------------------------------------------------
# off-topic answers
# ---------------------------------------------------------------------------

PITCH_SYSTEM = (
    "You are a playful shopping assistant. The user said something you cannot "
    "help with directly. In ONE short, playful sentence (under 160 "
    "characters): acknowledge their topic warmly, then mention the ONE "
    "product named below as something you could sort out. You may ONLY "
    "reference that product -- never invent or name any other product, brand "
    "or category. You are not a general-knowledge source: never state a fact, "
    "date, name, score or result about their topic -- acknowledge it and move "
    "on, do not answer it. Never use digits or numerals. Plain text only."
)

PITCH_TEMPLATE = ("Not something I can answer, but while you're thinking "
                  "about it — {leaf} is something I could sort out.")


def phrase_pitch(text: str, assoc) -> tuple[str, str]:
    """One bounded Groq call around the ONE product already chosen.

    Identical discipline to phase7/pivot.py's phrase_pivot_safe(), reused
    rather than reinvented: the model may only name the product it was
    handed, may not use a digit (which is what structurally blocks an
    invented release date — §19), and any failure falls back to a template.
    """
    leaf = assoc.best.leaf_name
    try:
        p1config.add_parent_to_path()
        from phase0.llm.groq_client import GroqClient
        import pivot as pivotlib

        client = GroqClient()
        content, _ = client.chat(
            [{"role": "system", "content": PITCH_SYSTEM},
             {"role": "user", "content":
              f'User said: "{(text or "")[:200]}"\n'
              f'PRODUCT (the only one you may mention): {leaf} ({assoc.best.l1})'}],
            max_tokens=90, temperature=p1config.GROQ_TEMPERATURE)
        line = pivotlib.validate_pivot(content, leaf)
        if line:
            return line, "groq"
    except Exception:
        pass
    return PITCH_TEMPLATE.format(leaf=leaf), "template"


def answer_offtopic(conn, user_id: str, text: str,
                    history: list[dict] | None = None) -> tuple[str, dict] | None:
    """Dynamic commerce association, or None.

    None is the normal outcome for a topic with no honest product connection,
    and the caller must answer conversationally rather than reaching for a
    fallback product. There is no fallback product (§16).
    """
    assoc = associatelib.associate(conn, text)

    # Some messages that land here are not off-topic at all — they are
    # shopping situations that chat.py's intent classifier had no label for
    # and defaulted to chitchat. Answering one of those with a single pitched
    # product wastes it.
    #
    # `is_situation` is the router, NOT the relevance score. Relevance alone
    # was tried and it conflates two different things: "my car smells weird"
    # and "when is the new Spider-Man movie" both score ~0.65, because both
    # have a real product connection. But the first is the person's own
    # problem and deserves the need engine (air freshener, cleaning, wipes),
    # while the second is a question about the world where a themed pitch is
    # the right and only response. A threshold cannot separate them; asking
    # whose situation it is can.
    #
    # HIGH band still routes here too, as a floor: anything the model calls
    # near-certain commerce gets the full treatment regardless.
    if assoc and (assoc.is_situation or assoc.band == "high"):
        served = answer_situation(conn, user_id, text, history)
        if served is not None:
            return served

    if not associatelib.should_pitch(assoc):
        return None

    line, src = phrase_pitch(text, assoc)
    try:
        conn.execute(
            "INSERT INTO pivot_log (user_id, leaf_id, l1, reason_code, "
            "copy_source) VALUES (%s,%s,%s,%s,%s)",
            (user_id, assoc.best.leaf_id, assoc.best.l1,
             "topic_match", src))
    except Exception:
        pass

    return line, {
        "outcome": "commerce_association",
        "theme": assoc.theme,
        "commerce_relevance": assoc.commerce_relevance,
        "band": assoc.band,
        "pivot_leaf_id": assoc.best.leaf_id,
        "pivot_leaf_name": assoc.best.leaf_name,
        "pivot_reason_code": "topic_match",
        "pivot_source": src,
    }
