"""Phase 8 — the clarify-then-draft state machine.

Sits on top of Phase 6 the same way Phase 7's pivot.py/live_suggest.py do:
chat.py checks for a pending draft before its own classify()-based routing
and delegates every turn of the wizard to handle_draft_turn() here. No
model anywhere in this file (D1) — budget/quantity parsing and every list
decision reuse the same deterministic building blocks used everywhere else
(budget.parse_budget, resolve.resolve, engine.build_draft).

State lives in occasion_draft, one row per user (phase8/schema_phase8.sql),
stage in {awaiting_budget, awaiting_quantity, awaiting_selection}. Nothing
is written to list_line until the surface calls the commit endpoint
(phase4/app.py) — that is the whole point of this being a DRAFT.
"""

from __future__ import annotations

import json
import re

import engine
from budget import parse_budget
from resolve import resolve

_QTY_RE = re.compile(r"\d+")

# Same escape hatch on every stage: a pending draft must never trap an
# unrelated message. "clear the list" or a different, confidently resolved
# occasion both mean the shopper moved on — abandon rather than insist.
_CLEAR_RE = re.compile(
    r"^\s*(clear|empty|reset|wipe|start over)\b"
    r"|\bremove\s+all\b|\bdelete\s+(all|everything)\b", re.I)

_REMOVE_EDIT_RE = re.compile(
    r"^\s*(?:remove|take off|drop|delete)\s+(?:the\s+)?(.+?)\s*[.!]?\s*$", re.I)
_ADD_EDIT_RE = re.compile(
    r"^\s*(?:add|include|put back)\s+(?:the\s+)?(.+?)\s*[.!]?\s*$", re.I)


def get_draft(conn, user_id: str) -> dict | None:
    row = conn.execute(
        "SELECT occasion_id, stage, budget_paise, quantity_n, "
        "draft_items, excluded_for_budget FROM occasion_draft WHERE user_id = %s",
        (user_id,)).fetchone()
    if not row:
        return None
    return {
        "occasion_id": row[0], "stage": row[1], "budget_paise": row[2],
        "quantity_n": row[3], "draft_items": row[4] or [],
        "excluded_for_budget": row[5] or [],
    }


def _occ_for(conn, occasion_id: int) -> engine.OccasionMatch | None:
    row = conn.execute(
        "SELECT occasion_id, phrase, canonical_name, kind, servable, sensitive, "
        "ask_budget, ask_quantity, quantity_unit_label FROM occasion "
        "WHERE occasion_id = %s", (occasion_id,)).fetchone()
    if not row:
        return None
    return engine.OccasionMatch(*row, confidence=1.0, match_kind="exact")


def _abandon(conn, user_id: str) -> None:
    conn.execute("DELETE FROM occasion_draft WHERE user_id = %s", (user_id,))


def _looks_like_topic_change(conn, text: str, draft: dict, embedder) -> bool:
    if _CLEAR_RE.search(text):
        return True
    occ = engine.resolve_occasion(conn, engine.strip_budget(text), embedder)
    return bool(occ and occ.occasion_id != draft["occasion_id"]
                and occ.match_kind in ("exact", "alias"))


def _reply(text: str, stage: str, **extra) -> dict:
    return {"reply": text, "intent": "occasion_draft", "intent_src": "deterministic",
            "payload": {"draft_stage": stage, **extra}}


def _line_to_dict(ln: engine.DraftLine) -> dict:
    return {"leaf_id": ln.leaf_id, "leaf_name": ln.leaf_name, "l1": ln.l1,
            "l2": ln.l2, "strength": ln.strength, "unit_qty": ln.unit_qty,
            "unit_price_paise": ln.unit_price_paise,
            "line_total_paise": ln.line_total_paise}


def _persist_items(conn, user_id: str, items: list[dict], excluded: list[dict]) -> None:
    conn.execute(
        "UPDATE occasion_draft SET draft_items=%s, excluded_for_budget=%s, "
        "updated_at=now() WHERE user_id = %s",
        (json.dumps(items), json.dumps(excluded), user_id))


def _render_draft(occ: engine.OccasionMatch, items: list[dict], excluded: list[dict]) -> str:
    if not items and not excluded:
        return (f"I couldn't find anything for the {occ.canonical_name.lower()} "
                f"list. Say \"add X\" to start one by hand.")
    if not items:
        names = ", ".join(i["leaf_name"] for i in excluded)
        return (f"Nothing fit that budget for the {occ.canonical_name.lower()} "
                f"list — everything ({names}) came out over. Say a higher "
                f"figure, or \"add X\" to include something anyway.")
    total = sum(i["line_total_paise"] or 0 for i in items)
    n = len(items)
    # Phase 11 — the item names used to be comma-joined into this sentence
    # ("Here's your birthday party list: Cola x3, Chips x2, ..."), which is
    # the paragraph the tick list replaces. The TOTAL stays: it is a fact
    # about the whole set that no per-row checkbox carries.
    bits = [f"Your {occ.canonical_name.lower()} list has {n} "
            f"item{'' if n == 1 else 's'}, ₹{total // 100} in total."]
    if excluded:
        # These are NOT in the tick list — they were cut for budget, and D6
        # forbids dropping them silently, so they stay named in prose.
        names = ", ".join(i["leaf_name"] for i in excluded)
        bits.append(f"Over budget, so left out for now: {names}. Say "
                    f"\"add X\" if you want one anyway.")
    bits.append('Tick what you want below, or say "remove X" / "add X" to '
                'change the draft itself.')
    return " ".join(bits)


def _generate_and_render(conn, user_id: str, occ: engine.OccasionMatch, draft: dict) -> dict:
    d = engine.build_draft(conn, occ, quantity_n=draft["quantity_n"],
                           budget_paise=draft["budget_paise"])
    items = [_line_to_dict(ln) for ln in d.items]
    excluded = [_line_to_dict(ln) for ln in d.excluded_for_budget]
    conn.execute(
        "UPDATE occasion_draft SET stage='awaiting_selection', "
        "draft_items=%s, excluded_for_budget=%s, updated_at=now() "
        "WHERE user_id = %s",
        (json.dumps(items), json.dumps(excluded), user_id))
    reply = _render_draft(occ, items, excluded)
    return _reply(reply, "awaiting_selection", items=items, excluded_for_budget=excluded)


def start_draft(conn, user_id: str, occ: engine.OccasionMatch,
                initial_budget_paise: int | None = None) -> dict:
    """Every occasion that reaches here has ask_budget=true (chat.py only
    calls this when a.occasion.ask_budget). `initial_budget_paise` lets a
    budget already stated in the SAME message that triggered the occasion
    ("what do I need for a birthday party under 2000") skip straight past
    the question that would otherwise just repeat what was already said."""
    conn.execute(
        "INSERT INTO occasion_draft (user_id, occasion_id, stage, budget_paise) "
        "VALUES (%s,%s,'awaiting_budget',%s) ON CONFLICT (user_id) DO UPDATE SET "
        "occasion_id=EXCLUDED.occasion_id, stage='awaiting_budget', "
        "budget_paise=EXCLUDED.budget_paise, quantity_n=NULL, draft_items='[]', "
        "excluded_for_budget='[]', updated_at=now()",
        (user_id, occ.occasion_id, initial_budget_paise))

    if initial_budget_paise is None:
        return _reply(f"What's your budget for the {occ.canonical_name.lower()} list?",
                     "awaiting_budget")

    draft = {"occasion_id": occ.occasion_id, "budget_paise": initial_budget_paise,
             "quantity_n": None}
    if occ.ask_quantity:
        conn.execute(
            "UPDATE occasion_draft SET stage='awaiting_quantity', updated_at=now() "
            "WHERE user_id = %s", (user_id,))
        return _reply(f"Got it, ₹{initial_budget_paise // 100} budget. How many "
                     f"{occ.quantity_unit_label}?", "awaiting_quantity")
    return _generate_and_render(conn, user_id, occ, draft)


def _handle_awaiting_budget(conn, user_id: str, text: str,
                            occ: engine.OccasionMatch, draft: dict, embedder) -> dict | None:
    budget = parse_budget(text)
    if budget.stated:
        conn.execute(
            "UPDATE occasion_draft SET budget_paise=%s, updated_at=now() "
            "WHERE user_id = %s", (budget.paise, user_id))
        draft["budget_paise"] = budget.paise
        if occ.ask_quantity:
            conn.execute(
                "UPDATE occasion_draft SET stage='awaiting_quantity', updated_at=now() "
                "WHERE user_id = %s", (user_id,))
            return _reply(f"Got it. How many {occ.quantity_unit_label}?",
                         "awaiting_quantity")
        return _generate_and_render(conn, user_id, occ, draft)

    if budget.ask:
        # 3.4 discipline, same as engine.assemble()'s ask_budget outcome —
        # intent detected, amount unreadable. Ask; never infer.
        return _reply("I spotted a budget but couldn't read the amount — "
                     "what's the figure?", "awaiting_budget")

    if _looks_like_topic_change(conn, text, draft, embedder):
        _abandon(conn, user_id)
        return None

    return _reply(f"What's your budget for the {occ.canonical_name.lower()} list?",
                 "awaiting_budget")


def _handle_awaiting_quantity(conn, user_id: str, text: str,
                              occ: engine.OccasionMatch, draft: dict, embedder) -> dict | None:
    m = _QTY_RE.search(text)
    if m:
        n = int(m.group(0))
        conn.execute(
            "UPDATE occasion_draft SET quantity_n=%s, updated_at=now() "
            "WHERE user_id = %s", (n, user_id))
        draft["quantity_n"] = n
        return _generate_and_render(conn, user_id, occ, draft)

    if _looks_like_topic_change(conn, text, draft, embedder):
        _abandon(conn, user_id)
        return None

    return _reply(f"How many {occ.quantity_unit_label}?", "awaiting_quantity")


def _find_line(items: list[dict], leaf_id: int) -> dict | None:
    return next((i for i in items if i["leaf_id"] == leaf_id), None)


def _handle_awaiting_selection(conn, user_id: str, text: str,
                               occ: engine.OccasionMatch, draft: dict, embedder) -> dict | None:
    items, excluded = draft["draft_items"], draft["excluded_for_budget"]

    # Unlike the two earlier stages, only an unambiguous "clear" abandons
    # here -- NOT a resolved-occasion check, since an edit like "add rajma
    # masala" could spuriously look like a new occasion mid-review. A fully
    # rendered draft still must not trap someone who wants out (same
    # "nobody should get stuck" discipline as every other stage).
    if _CLEAR_RE.search(text):
        _abandon(conn, user_id)
        return None

    m = _REMOVE_EDIT_RE.match(text)
    if m:
        res = resolve(conn, m.group(1), embedder=embedder)
        removed_name = None
        if res.resolved:
            if _find_line(items, res.leaf_id):
                items = [i for i in items if i["leaf_id"] != res.leaf_id]
                removed_name = res.leaf_name
            elif _find_line(excluded, res.leaf_id):
                excluded = [i for i in excluded if i["leaf_id"] != res.leaf_id]
                removed_name = res.leaf_name
        _persist_items(conn, user_id, items, excluded)
        prefix = (f"Took {removed_name} off the list. " if removed_name else
                 f"I don't recognise \"{m.group(1)}\" on this list. ")
        return _reply(prefix + _render_draft(occ, items, excluded),
                     "awaiting_selection", items=items, excluded_for_budget=excluded)

    m = _ADD_EDIT_RE.match(text)
    if m:
        res = resolve(conn, m.group(1), embedder=embedder)
        if not res.resolved:
            reply = (f"I don't recognise \"{m.group(1)}\". "
                     + _render_draft(occ, items, excluded))
            return _reply(reply, "awaiting_selection", items=items,
                         excluded_for_budget=excluded)
        if _find_line(items, res.leaf_id):
            reply = f"{res.leaf_name} is already on the list. " + _render_draft(occ, items, excluded)
            return _reply(reply, "awaiting_selection", items=items,
                         excluded_for_budget=excluded)
        cut = _find_line(excluded, res.leaf_id)
        if cut:
            items, excluded = items + [cut], [i for i in excluded if i["leaf_id"] != res.leaf_id]
        else:
            price = conn.execute(
                "SELECT min(price_paise) FROM product WHERE leaf_id = %s",
                (res.leaf_id,)).fetchone()
            price_paise = price[0] if price and price[0] is not None else None
            items = items + [{"leaf_id": res.leaf_id, "leaf_name": res.leaf_name,
                              "l1": None, "l2": None, "strength": 0.0, "unit_qty": 1,
                              "unit_price_paise": price_paise,
                              "line_total_paise": price_paise}]
        _persist_items(conn, user_id, items, excluded)
        reply = f"Added {res.leaf_name}. " + _render_draft(occ, items, excluded)
        return _reply(reply, "awaiting_selection", items=items, excluded_for_budget=excluded)

    # Neither an edit nor a recognised command -- re-render with a hint.
    # The draft is already fully rendered and committing is the button's
    # job (POST /api/occasion/draft/commit), so an ambiguous message here
    # should never abandon a draft the user is actively looking at.
    reply = 'Not sure what you mean — ' + _render_draft(occ, items, excluded)
    return _reply(reply, "awaiting_selection", items=items, excluded_for_budget=excluded)


_STAGE_HANDLERS = {
    "awaiting_budget": _handle_awaiting_budget,
    "awaiting_quantity": _handle_awaiting_quantity,
    "awaiting_selection": _handle_awaiting_selection,
}


def handle_draft_turn(conn, user_id: str, text: str, embedder=None) -> dict | None:
    """The one entry point chat.py calls before its own classify()-based
    routing. Returns None when there is nothing to do (no pending draft) or
    when the draft was just abandoned (row already deleted) — both cases
    mean "handle this message normally," which is exactly what falling
    through to classify() does."""
    draft = get_draft(conn, user_id)
    if draft is None:
        return None
    occ = _occ_for(conn, draft["occasion_id"])
    if occ is None:
        _abandon(conn, user_id)
        return None
    handler = _STAGE_HANDLERS.get(draft["stage"])
    if handler is None:
        _abandon(conn, user_id)
        return None
    return handler(conn, user_id, text, occ, draft, embedder)
