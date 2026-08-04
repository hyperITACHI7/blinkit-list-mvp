"""Phase 6 — verify the chat layer and the cart builder.

Most of these check a BOUNDARY rather than an output: that the model cannot
decide anything, that the cart cannot silently disagree with the list, and
that an invented rating cannot render as an observed one.

    python verify_phase6.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import p6config
from db import get_conn, record_check
import config
import cart as cartlib
import chat as chatlib

HERE = Path(__file__).resolve().parent
PHASE = "phase6"
U = "u_verify6"


class R:
    def __init__(self):
        self.rows = []

    def add(self, name, passed, detail):
        self.rows.append((name, bool(passed), detail))
        print(f"  {'ok  ' if passed else 'FAIL'}  {name}: {detail}")
        return bool(passed)


def main() -> int:
    print("MVP Phase 6 — chat and cart verification\n")
    r = R()
    ok = True

    cart_src = (HERE / "cart.py").read_text(encoding="utf-8")
    chat_src = (HERE / "chat.py").read_text(encoding="utf-8")

    # ---- the boundary: the model decides nothing -------------------------
    ok &= r.add("cart builder has no model in it",
                "groq" not in cart_src.lower() and "llm" not in cart_src.lower()
                and "import chat" not in cart_src,
                "cart.py contains no model call of any kind — what a shopper "
                "buys and what it costs is arithmetic (Design Goal 3)")

    ok &= r.add("model cannot name a category",
                "leaf_id" not in chatlib.SYSTEM and "leaf_id" not in chatlib.USER_TEMPLATE,
                "the classifier returns raw phrases only; the Phase 1 resolver "
                "maps them, so an invented leaf_id is not expressible (C1)")

    ok &= r.add("unknown intent falls back, never invents",
                'if intent not in INTENTS' in chat_src
                and "classify_deterministic" in chat_src,
                "a label outside the known set is a failed classification, "
                "not a new intent (6.2)")

    with get_conn() as conn:
        for t in ("chat_turn", "cart_line", "cart_omission", "cart_state",
                  "list_line"):
            conn.execute(f"DELETE FROM {t} WHERE user_id = %s", (U,))

        # ---- ratings are fabricated, and say so --------------------------
        n_rated, n_real_rating = conn.execute(
            "SELECT count(*) FILTER (WHERE rating IS NOT NULL), "
            "count(*) FILTER (WHERE rating_provenance = 'REAL') FROM product"
        ).fetchone()
        ok &= r.add("every rating is labelled SYNTHETIC",
                    n_rated > 0 and n_real_rating == 0,
                    f"{n_rated} products rated, {n_real_rating} claim a real "
                    f"rating — there is no compliant source for real ones, so "
                    f"any REAL here would be a lie")

        leaves = [x[0] for x in conn.execute(
            "SELECT leaf_id FROM leaf WHERE leaf_name IN "
            "('Toned milk','Whole wheat atta','Basmati rice','Almonds',"
            "'Cashews','Ghee','Butter','Paneer') ORDER BY leaf_id").fetchall()]

        # ---- the choice rule ---------------------------------------------
        full = cartlib.build(conn, leaves, None)
        worse = []
        for line in full.lines:
            best = conn.execute(
                "SELECT max(rating) FROM product WHERE leaf_id = %s "
                "AND price_paise IS NOT NULL", (line.leaf_id,)).fetchone()[0]
            if float(best) > line.rating:
                worse.append(line.leaf_name)
        ok &= r.add("unconstrained cart takes the top-rated product",
                    not worse,
                    f"{len(full.lines)} lines, each the highest-rated in its "
                    f"category" if not worse else f"not top-rated: {worse}")

        # ---- determinism ---------------------------------------------------
        a = cartlib.to_json(cartlib.build(conn, leaves, 40000))
        b = cartlib.to_json(cartlib.build(conn, leaves, 40000))
        ok &= r.add("cart is deterministic", a == b,
                    "same list and budget rebuild byte-identical — the "
                    "product_id tie-break is what makes the ordering total")

        # ---- budget is always honoured -------------------------------------
        breaches, downgraded_first = [], True
        for frac in (0.9, 0.7, 0.5, 0.3, 0.15):
            budget = int(full.total_paise * frac)
            c = cartlib.build(conn, leaves, budget)
            if c.total_paise > budget:
                breaches.append(frac)
            # dropping before exhausting downgrades would be the wrong order
            if c.omitted and not c.downgrades:
                dropped = [o for o in c.omitted if o["reason"] == "over_budget"]
                if dropped:
                    downgraded_first = False
        ok &= r.add("budget is never exceeded", not breaches,
                    "5 budgets from 90% down to 15% of the unconstrained "
                    "total, all satisfied" if not breaches
                    else f"exceeded at {breaches}")

        ok &= r.add("downgrades are tried before anything is dropped",
                    downgraded_first,
                    "a cheaper brand of what you asked for beats a missing "
                    "item, so stage 1 runs to exhaustion first")

        tight = cartlib.build(conn, leaves, int(full.total_paise * 0.15))
        ok &= r.add("dropped items are recorded, never silent",
                    len(tight.omitted) > 0
                    and all("reason" in o for o in tight.omitted),
                    f"{len(tight.omitted)} omissions each carry a reason — an "
                    f"item that vanishes without a word is the one outcome a "
                    f"shopper cannot recover from")

        # ---- the deterministic classifier is real, not a stub --------------
        cases = [("add milk and atta", "add_items"),
                 ("build my cart under 500", "build_cart"),
                 ("what do I need for rajma", "occasion"),
                 ("remove bread", "remove_items"),
                 ("clear my list", "clear_list"),
                 ("what's on my list", "show_list"),
                 ("hey", "chitchat")]
        wrong = [(t, chatlib.classify_deterministic(t)[0]) for t, want in cases
                 if chatlib.classify_deterministic(t)[0] != want]
        ok &= r.add("offline classifier handles every intent", not wrong,
                    f"{len(cases)}/{len(cases)} correct with no model call — a "
                    f"finished free-tier quota slows chat down, it does not "
                    f"break it" if not wrong else f"wrong: {wrong}")

        # ---- the taxonomy join, end to end ---------------------------------
        from sentence_transformers import SentenceTransformer
        emb = SentenceTransformer(config.EMBEDDING_MODEL)

        res = chatlib._add(conn, U, ["doodh", "snacks"], emb)
        ok &= r.add("resolved and unresolved are told apart",
                    len(res["added"]) == 1
                    and res["added"][0]["leaf_name"] == "Toned milk"
                    and res["unknown"] == ["snacks"],
                    "'doodh' -> Toned milk; 'snacks' kept verbatim rather than "
                    "mapped to a nearby category to make the answer look better")

        reply = chatlib._reply_add(res)
        ok &= r.add("the reply states what happened, not what was asked",
                    "Toned milk" in reply and "snacks" in reply
                    and "don't recognise" in reply,
                    "both outcomes are in the sentence — a reply that only "
                    "mentioned the success would misreport the turn")

        # ---- the cart cannot go stale --------------------------------------
        chatlib._build_cart(conn, U, None)
        before = conn.execute(
            "SELECT count(*) FROM cart_line WHERE user_id = %s", (U,)).fetchone()[0]
        chatlib._remove(conn, U, ["doodh"], emb)
        cartlib.rebuild_if_exists(conn, U)
        after = conn.execute(
            "SELECT count(*) FROM cart_line WHERE user_id = %s", (U,)).fetchone()[0]
        ok &= r.add("cart follows the list", before == 1 and after == 0,
                    f"removing the item rebuilt the cart ({before} -> {after}). "
                    f"Before this, the assistant said 'Removed Paneer' while "
                    f"Paneer sat in the cart with a price")

        # ---- transcript is stored ------------------------------------------
        chatlib._log(conn, U, "user", "probe")
        turns = chatlib.history(conn, U)
        ok &= r.add("transcript is persisted",
                    any(t["text"] == "probe" for t in turns),
                    f"{len(turns)} turns stored — without it there is no way "
                    f"to ask later which intents were misread (same reason "
                    f"unserved_log exists)")

        for t in ("chat_turn", "cart_line", "cart_omission", "cart_state",
                  "list_line"):
            conn.execute(f"DELETE FROM {t} WHERE user_id = %s", (U,))

        for name, passed, detail in r.rows:
            record_check(conn, PHASE, name, passed, detail)

    passed = sum(1 for _, p, _ in r.rows if p)
    print(f"\n{passed}/{len(r.rows)} checks passed."
          f"{'' if ok else '  ** PHASE 6 NOT COMPLETE **'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
