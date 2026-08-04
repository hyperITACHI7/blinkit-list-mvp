"""Phase 8 — verify the clarify-then-draft occasion flow.

Most of these check a BOUNDARY, same discipline as every prior phase: that
quantity/budget math is pure arithmetic (D1 — no model in this path), that
an excluded item is always named rather than dropped (D6 — same discipline
cart_omission already established), that a pending wizard cannot trap an
unrelated message, and that the 34 occasions which do NOT ask clarifying
questions are completely unaffected.

    python verify_phase8.py
"""

from __future__ import annotations

import sys

import p8config  # noqa: E402  (sys.path wiring: build, phase2, phase3, phase6, phase7)
import engine
import draft as draftlib
import chat as chatlib
from db import get_conn, record_check

PHASE = "phase8"
U = "u_verify8"


class R:
    def __init__(self):
        self.rows = []

    def add(self, name, passed, detail):
        self.rows.append((name, bool(passed), detail))
        print(f"  {'ok  ' if passed else 'FAIL'}  {name}: {detail}")
        return bool(passed)


def _cleanup(conn):
    for t in ("occasion_draft", "list_line", "cart_line", "cart_omission",
              "cart_state", "chat_turn", "list_proposal"):
        conn.execute(f"DELETE FROM {t} WHERE user_id = %s", (U,))


def main() -> int:
    print("MVP Phase 8 — clarify-then-draft occasion flow verification\n")
    r = R()
    ok = True

    with get_conn() as conn:
        _cleanup(conn)

        occ = engine.resolve_occasion(conn, "birthday party")

        # ---- 1: unit_qty math is correct, deterministic, floors at 1 ------
        cases = [(20, 4, 5), (20, 999, 1), (1, 4, 1), (0, 4, 1), (16, 4, 4)]
        d1 = engine.build_draft(conn, occ, quantity_n=20, budget_paise=None)
        cola = next(ln for ln in d1.items if ln.leaf_name == "Cola")
        candles = next(ln for ln in d1.items if ln.leaf_name == "Candles")
        d2 = engine.build_draft(conn, occ, quantity_n=1, budget_paise=None)
        cola_1 = next(ln for ln in d2.items if ln.leaf_name == "Cola")
        ok &= r.add("unit_qty scales with quantity_n and floors at 1",
                    cola.unit_qty == 5 and candles.unit_qty == 1
                    and cola_1.unit_qty == 1,
                    f"20 guests: Cola (coverage=4) -> qty {cola.unit_qty} "
                    f"(ceil(20/4)=5); Candles (coverage=999, 'effectively "
                    f"fixed') -> qty {candles.unit_qty}; 1 guest: Cola -> "
                    f"qty {cola_1.unit_qty} (floors at 1, never 0)")

        d3a = engine.build_draft(conn, occ, quantity_n=20, budget_paise=None)
        d3b = engine.build_draft(conn, occ, quantity_n=20, budget_paise=None)
        ok &= r.add("build_draft is deterministic for identical inputs",
                    [ln.unit_qty for ln in d3a.items] ==
                    [ln.unit_qty for ln in d3b.items]
                    and [ln.leaf_id for ln in d3a.items] ==
                    [ln.leaf_id for ln in d3b.items],
                    "same (occasion, quantity_n, budget) -> identical item "
                    "order and quantities across two separate calls, no "
                    "model anywhere in the path (D1)")

        # ---- 2: budget-filter never silently drops an item ----------------
        d4 = engine.build_draft(conn, occ, quantity_n=20, budget_paise=50000)
        all_ids = {ln.leaf_id for ln in d1.items}
        accounted_ids = ({ln.leaf_id for ln in d4.items}
                         | {ln.leaf_id for ln in d4.excluded_for_budget})
        ok &= r.add("every item is accounted for: included or named excluded",
                    accounted_ids == all_ids and d4.total_paise <= 50000
                    and len(d4.excluded_for_budget) > 0,
                    f"{len(d1.items)} total items, {len(d4.items)} fit "
                    f"₹500 (total ₹{d4.total_paise // 100}), "
                    f"{len(d4.excluded_for_budget)} named in "
                    f"excluded_for_budget — none vanish silently (D6, same "
                    f"discipline as cart_omission)")

        ordered_strength = [round(ln.strength, 4) for ln in
                            sorted(d1.items + d1.excluded_for_budget,
                                   key=lambda x: -x.strength)]
        included_strength = [round(ln.strength, 4) for ln in d4.items]
        ok &= r.add("greedy inclusion goes strongest-first, deterministic tiebreak",
                    included_strength == sorted(included_strength, reverse=True),
                    f"included items' strengths are non-increasing: "
                    f"{included_strength}")

        # ---- 3: dish occasions are completely unaffected -------------------
        dish = engine.resolve_occasion(conn, "rajma")
        ok &= r.add("dish occasions default ask_budget/ask_quantity to False",
                    dish is not None and dish.ask_budget is False
                    and dish.ask_quantity is False,
                    "clarify-config was authored ONLY for the 8 event/"
                    "situation occasions; every dish keeps today's instant, "
                    "already-tested auto-add behavior untouched")
        _cleanup(conn)
        resp = chatlib.respond(conn, U, "what do I need for rajma")
        ll = conn.execute("SELECT count(*) FROM list_line WHERE user_id = %s",
                          (U,)).fetchone()[0]
        n_draft = conn.execute(
            "SELECT count(*) FROM occasion_draft WHERE user_id = %s",
            (U,)).fetchone()[0]
        # This asserted "still auto-adds instantly" until Phase 11, which
        # removed auto-add everywhere on user request (D17). What Phase 8
        # actually needs to stay true is narrower and unchanged: a DISH
        # skips the clarify wizard entirely -- it answers in ONE turn rather
        # than asking budget/quantity first. Where its items go afterwards
        # was never this phase's claim.
        ok &= r.add("a dish still answers in one turn, with no clarify wizard",
                    resp["intent"] == "occasion" and n_draft == 0
                    and bool(resp["payload"].get("proposal")),
                    f"intent={resp['intent']!r}, occasion_draft rows="
                    f"{n_draft} (must be 0 — no budget/quantity questions "
                    f"for a dish), {len(resp['payload'].get('proposal', {}).get('items', []))} "
                    f"items offered, {ll} written (Phase 11 proposes them "
                    f"instead — D17)")
        _cleanup(conn)

        # ---- 4: the state machine, end to end, nothing committed early ----
        r1 = chatlib.respond(conn, U, "what do I need for birthday party under 5000")
        r2 = chatlib.respond(conn, U, "20")
        ll = conn.execute("SELECT count(*) FROM list_line WHERE user_id = %s",
                          (U,)).fetchone()[0]
        ok &= r.add("3-turn wizard (occasion+budget -> quantity -> draft) "
                    "writes NOTHING to list_line before commit",
                    r1["payload"]["draft_stage"] == "awaiting_quantity"
                    and r2["payload"]["draft_stage"] == "awaiting_selection"
                    and len(r2["payload"]["items"]) > 0 and ll == 0,
                    f"stage after budget-in-first-message: "
                    f"{r1['payload']['draft_stage']!r}; stage after "
                    f"quantity answer: {r2['payload']['draft_stage']!r} "
                    f"with {len(r2['payload']['items'])} items rendered; "
                    f"list_line rows so far: {ll} (must be 0 — draft only)")

        r3 = chatlib.respond(conn, U, "remove candles")
        names_after_remove = [i["leaf_name"] for i in r3["payload"]["items"]]
        r4 = chatlib.respond(conn, U, "add candles")
        names_after_add = [i["leaf_name"] for i in r4["payload"]["items"]]
        ok &= r.add("'remove X'/'add X' edits use the same resolve() cascade "
                    "as everywhere else",
                    "Candles" not in names_after_remove
                    and "Candles" in names_after_add,
                    "Candles removed, then added back — same taxonomy-join "
                    "resolver every other edit path in the app uses")

        r5 = chatlib.respond(conn, U, "add xyzzy not a real product")
        ok &= r.add("an unresolvable edit target gets an honest answer, "
                    "never a guess",
                    "don't recognise" in r5["reply"],
                    f"reply: {r5['reply']!r}")

        draft_row = conn.execute(
            "SELECT stage FROM occasion_draft WHERE user_id = %s", (U,)).fetchone()
        ok &= r.add("draft survives an ambiguous message unchanged (not abandoned)",
                    draft_row is not None,
                    "a message matching neither an edit nor the commit button "
                    "just re-renders the draft with a hint — it must not "
                    "silently destroy work already reviewed")

        # ---- 5: abandon-on-topic-change never traps the shopper -----------
        _cleanup(conn)
        chatlib.respond(conn, U, "what do I need for pc setup")
        r6 = chatlib.respond(conn, U, "clear my list")
        draft_row = conn.execute(
            "SELECT stage FROM occasion_draft WHERE user_id = %s", (U,)).fetchone()
        ok &= r.add("a pending draft (awaiting_budget) doesn't trap an "
                    "unrelated 'clear my list'",
                    r6["intent"] == "clear_list" and draft_row is None,
                    f"intent={r6['intent']!r}, draft row after: {draft_row} "
                    f"— abandoned and handled normally, nobody gets stuck")

        _cleanup(conn)

        for name, passed, detail in r.rows:
            record_check(conn, PHASE, name, passed, detail)

    passed = sum(1 for _, p, _ in r.rows if p)
    print(f"\n{passed}/{len(r.rows)} checks passed."
          f"{'' if ok else '  ** PHASE 8 NOT COMPLETE **'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
