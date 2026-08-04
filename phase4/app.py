"""Phase 4 — the surfaces (§8).

A Flask app serving one mobile device frame with two states and a continuous
transition between them. Per §8.2 the home screen is not set dressing: it is
the only frame in which "the widget fires before app selection" is visible.

    python app.py          -> http://localhost:8700

RUNTIME CONTRACT — narrowed in Phase 6, and worth reading carefully.

Originally: "no Groq call ever happens here." That is no longer true, and
pretending otherwise would be the dishonest option. `/api/chat` makes ONE live
classification call per message, because a chatbot cannot be pre-generated the
way nudge copy was.

What still holds, and is what the claim was actually protecting:

  - Page loads and every non-chat route are still free and instant (§3).
  - Suggestion copy is still read from the Phase 3 `nudge_copy` cache, never
    generated at request time.
  - The model still decides NOTHING. It labels a message; deterministic code
    resolves items, picks products, and does the arithmetic (Design Goal 3).
  - Chat degrades to a keyword classifier when Groq is unavailable, so a
    finished free-tier quota slows the product down rather than breaking it.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory

HERE = Path(__file__).resolve().parent
MVP = HERE.parent
for p in (MVP / "build", MVP / "phase2", MVP / "phase3", MVP / "phase6",
          MVP / "phase8", MVP / "phase11"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import config as p1config            # noqa: E402
from copy_layer import get_copy      # noqa: E402
from db import get_conn              # noqa: E402
from engine import assemble          # noqa: E402
from resolve import resolve          # noqa: E402
# Imported as modules too, so embedder() can read the two ENABLE_* flags
# rather than hardcoding "they are off" in a second place.
import engine as engine_mod          # noqa: E402
import resolve as resolve_mod        # noqa: E402
import chat as chatlib               # noqa: E402
import cart as cartlib               # noqa: E402
import draft as draftlib             # noqa: E402
import proposal as proposallib       # noqa: E402

app = Flask(__name__, static_folder=str(HERE / "static"),
            template_folder=str(HERE / "templates"))

_EMBEDDER = None


def embedder():
    """The embedder, or None while every tier that would use it is disabled.

    Both embedding tiers are off on measured evidence — `resolve()`'s
    (D3, 22% precision) and `resolve_occasion()`'s (D13). Nothing downstream
    reads this object: it is threaded through `resolve()`, `assemble()` and
    `chat.respond()` purely so re-enabling stays a one-line change.
    `verify_phase7.py` already passes `embedder=None` throughout and scores
    19/19, which is the proof that None is a supported value everywhere.

    So loading it costs ~90 MB of model plus torch, to compute nothing. That
    is the single biggest thing standing between this app and a small
    container. Returning None keeps `sentence-transformers` out of
    requirements.txt entirely; re-enabling a tier means restoring the two
    lines below AND adding the dependency back.
    """
    global _EMBEDDER
    if not (getattr(resolve_mod, "ENABLE_EMBEDDING_TIER", False)
            or getattr(engine_mod, "ENABLE_OCCASION_EMBEDDING_TIER", False)):
        return None
    if _EMBEDDER is None:
        from sentence_transformers import SentenceTransformer
        _EMBEDDER = SentenceTransformer(p1config.EMBEDDING_MODEL)
    return _EMBEDDER


def rupees(paise):
    return None if paise is None else paise // 100


# ---------------------------------------------------------------------------
# list state
# ---------------------------------------------------------------------------
def read_list(conn, user_id: str) -> list[dict]:
    """`in_cart`/`omit_reason` are computed fresh on every read from
    `cart_line`/`cart_omission` — never stored on `list_line` and never fed
    back into `cart.list_leaf_ids()`'s exclusion logic. `ticked` keeps its
    existing, separate meaning ("I already have this, skip it when
    building"); the two combine only in how the surface RENDERS a row, not
    in what the auto-builder does with it — conflating them at the data
    level (not just the naming) would have been a real regression: an
    auto-ticked "successfully bought" item would get excluded by the very
    next rebuild.
    """
    rows = conn.execute(
        """
        SELECT ll.line_id, ll.raw_text, ll.source, ll.ticked, ll.remind_at,
               ll.leaf_id, l.leaf_name, l.l1, ll.quantity,
               (SELECT min(price_paise) FROM product p WHERE p.leaf_id = ll.leaf_id),
               EXISTS (SELECT 1 FROM cart_line cl
                       WHERE cl.user_id = ll.user_id AND cl.leaf_id = ll.leaf_id),
               (SELECT co.reason FROM cart_omission co
                WHERE co.user_id = ll.user_id AND co.leaf_id = ll.leaf_id)
        FROM list_line ll LEFT JOIN leaf l ON l.leaf_id = ll.leaf_id
        WHERE ll.user_id = %s ORDER BY ll.added_at, ll.line_id
        """, (user_id,)).fetchall()
    return [{
        "line_id": r[0], "raw_text": r[1], "source": r[2], "ticked": r[3],
        "remind_at": r[4].isoformat() if r[4] else None,
        "leaf_id": r[5], "leaf_name": r[6], "l1": r[7], "quantity": r[8],
        "price": rupees(r[9]),
        "resolved": r[5] is not None,
        "in_cart": r[10], "omit_reason": r[11],
    } for r in rows]


def list_leaf_ids(conn, user_id: str) -> list[int]:
    return [r[0] for r in conn.execute(
        "SELECT leaf_id FROM list_line WHERE user_id = %s AND leaf_id IS NOT NULL",
        (user_id,)).fetchall()]


# ---------------------------------------------------------------------------
# product tiles — 4.1: two independent provenance axes
# ---------------------------------------------------------------------------
def products_for(conn, leaf_id: int, limit: int = 3) -> list[dict]:
    """Products in a category.

    `product_id` and `rating` are not decoration: the browse screen needs the
    id to add a chosen product to the cart, and the rating is the whole basis
    on which the auto-builder picks. Without them every Add button carried
    `data-add="undefined"` and the browse flow could not work at all.
    """
    rows = conn.execute(
        """
        SELECT p.product_id, p.name, p.brand, p.quantity, p.price_paise,
               p.provenance, p.price_provenance, p.image_ref, p.source_url,
               p.rating, p.rating_count, p.mrp_paise,
               (SELECT count(*) FROM product q WHERE q.leaf_id = p.leaf_id),
               p.leaf_id
        FROM product p WHERE p.leaf_id = %s
        ORDER BY p.rating DESC NULLS LAST, p.price_paise, p.product_id
        LIMIT %s
        """, (leaf_id, limit)).fetchall()
    return [_product_json(r) for r in rows]


def _product_json(r) -> dict:
    """One product tile's worth of data.

    `mrp` and `off_pct` are derived here rather than in the template so the
    two can never disagree — a struck-through price with a percentage computed
    somewhere else is how storefronts end up advertising discounts that do not
    match their own arithmetic.
    """
    price, mrp = r[4], r[11]
    off = None
    if mrp and price and mrp > price:
        off = round((mrp - price) * 100 / mrp)
        if off < 1:
            off, mrp = None, None
    return {
        "product_id": r[0],
        "name": r[1], "brand": r[2], "quantity": r[3], "price": rupees(price),
        # Deliberately separate. A REAL_OFF product with a SYNTHETIC price must
        # never render a single badge implying both are real (edgecase 4.1).
        "provenance": r[5], "price_provenance": r[6],
        "image_ref": r[7], "source_url": r[8],
        "rating": float(r[9]) if r[9] is not None else None,
        "rating_count": r[10],
        # Invented, like the price. Badged separately (C3 / 4.1).
        "rating_provenance": "SYNTHETIC",
        # The MRP is part of the same fabrication as the price, so it carries
        # no badge of its own — `price_provenance` already covers both.
        "mrp": rupees(mrp) if mrp else None,
        "off_pct": off,
        "options": r[12] if len(r) > 12 else None,
        # The grid's stepper addresses cart lines by CATEGORY, because that is
        # the cart's unique key. Without this the tile could add a product but
        # never change its quantity again.
        "leaf_id": r[13] if len(r) > 13 else None,
    }


# ---------------------------------------------------------------------------
# routes
# ---------------------------------------------------------------------------
@app.get("/")
def index():
    return send_from_directory(str(HERE / "templates"), "index.html")


@app.get("/api/bootstrap")
def bootstrap():
    """Personas, starter chips, ghost-text examples, catalogue stats."""
    with get_conn() as conn:
        personas = [{
            "user_id": r[0], "name": r[1], "description": r[2],
            "adversarial": r[3], "history": r[4],
        } for r in conn.execute(
            """
            SELECT p.user_id, p.name, p.description, p.adversarial,
                   count(h.leaf_id)
            FROM persona p LEFT JOIN persona_history h USING (user_id)
            WHERE p.user_id <> 'u_quota_probe'
            GROUP BY 1,2,3,4 ORDER BY p.adversarial, p.user_id
            """).fetchall()]

        # Ghost text uses REAL servable occasions — 4.4 says nobody types a
        # sentence into a search box on faith, so the examples must work.
        examples = [r[0] for r in conn.execute(
            "SELECT canonical_name FROM occasion WHERE servable "
            "ORDER BY kind, occasion_id LIMIT 8").fetchall()]

        leaves, products, real = conn.execute(
            "SELECT (SELECT count(*) FROM leaf), (SELECT count(*) FROM product), "
            "(SELECT count(*) FROM product WHERE provenance='REAL_OFF')"
        ).fetchone()

    return jsonify({
        "personas": personas,
        "examples": examples,
        "starters": ["Weekly groceries", "Birthday party", "Rajma"],
        "stats": {"leaves": leaves, "products": products, "real_products": real},
    })


@app.get("/api/list")
def api_list():
    user_id = request.args.get("user_id", "u_weekly")
    with get_conn() as conn:
        return jsonify({"lines": read_list(conn, user_id)})


@app.post("/api/list/add")
def api_list_add():
    d = request.get_json(force=True)
    user_id, text = d.get("user_id", "u_weekly"), (d.get("text") or "").strip()
    source = d.get("source", "typed")
    if not text:
        return jsonify({"error": "empty"}), 400

    with get_conn() as conn:
        res = resolve(conn, text, embedder=embedder())
        conn.execute(
            "INSERT INTO list_line (user_id, leaf_id, raw_text, source) "
            "VALUES (%s, %s, %s, %s)",
            (user_id, res.leaf_id if res.resolved else None, text, source))
        # The cart is a view of the list, not a separate document — a line
        # added here must not leave the cart disagreeing with it.
        cartlib.rebuild_if_exists(conn, user_id)
        return jsonify({
            "lines": read_list(conn, user_id),
            "cart": read_cart(conn, user_id),
            # Surfaced so the UI can say "I don't recognise that" rather than
            # silently storing an unresolvable line.
            "resolved": res.resolved,
            "leaf_name": res.leaf_name,
            "match_kind": res.match_kind,
            "confidence": res.confidence,
        })


@app.post("/api/list/edit")
def api_list_edit():
    """Rewrite one list line in place, re-resolving what it now says.

    The text is put back through the Phase 1 resolver rather than kept as
    typed: editing "doodh" to "atta" has to change which category the line
    means, or the cart would go on building milk. An edit that no longer
    resolves is kept verbatim, exactly like a fresh unrecognised line.

    Empty text deletes the line — it is the obvious way to mean "not this
    after all", and offering a separate delete for the same intent is clutter.
    """
    d = request.get_json(force=True)
    user_id = d.get("user_id", "u_weekly")
    line_id = d.get("line_id")
    text = (d.get("text") or "").strip()
    if not line_id:
        return jsonify({"error": "line_id required"}), 400

    with get_conn() as conn:
        if not text:
            conn.execute(
                "DELETE FROM list_line WHERE user_id = %s AND line_id = %s",
                (user_id, line_id))
            cartlib.rebuild_if_exists(conn, user_id)
            return jsonify({"deleted": True,
                            "lines": read_list(conn, user_id),
                            "cart": read_cart(conn, user_id)})

        res = resolve(conn, text, embedder=embedder())
        conn.execute(
            "UPDATE list_line SET raw_text = %s, leaf_id = %s "
            "WHERE user_id = %s AND line_id = %s",
            (text, res.leaf_id if res.resolved else None, user_id, line_id))
        cartlib.rebuild_if_exists(conn, user_id)
        return jsonify({
            "deleted": False,
            "resolved": res.resolved,
            "leaf_name": res.leaf_name,
            "match_kind": res.match_kind,
            "lines": read_list(conn, user_id),
            "cart": read_cart(conn, user_id),
        })


@app.post("/api/list/remove")
def api_list_remove():
    d = request.get_json(force=True)
    with get_conn() as conn:
        user_id = d.get("user_id", "u_weekly")
        conn.execute("DELETE FROM list_line WHERE line_id = %s AND user_id = %s",
                     (d.get("line_id"), user_id))
        cartlib.rebuild_if_exists(conn, user_id)
        return jsonify({"lines": read_list(conn, user_id),
                        "cart": read_cart(conn, user_id)})


@app.post("/api/list/tick")
def api_list_tick():
    """Ticked means "I already have this / it's covered offline" — not a
    decorative check mark. `cart.list_leaf_ids()` excludes ticked lines, so
    the auto-builder stops spending budget on them; the rebuild here is what
    actually drops an already-auto-built line for it out of the cart."""
    d = request.get_json(force=True)
    user_id = d.get("user_id", "u_weekly")
    with get_conn() as conn:
        conn.execute("UPDATE list_line SET ticked = NOT ticked "
                     "WHERE line_id = %s AND user_id = %s",
                     (d.get("line_id"), user_id))
        cartlib.rebuild_if_exists(conn, user_id)
        return jsonify({"lines": read_list(conn, user_id),
                        "cart": read_cart(conn, user_id)})


@app.post("/api/list/qty")
def api_list_qty():
    """Per-item quantity on the LIST itself, before any cart exists.

    Feeds `cart.build()`'s starting qty via `list_quantities()` — once a
    cart is auto-built from this, it stays live through anything short of
    the shopper hand-picking a product or a cart-level qty edit (both mark
    the line `user_picked`, which is what actually freezes it)."""
    d = request.get_json(force=True)
    user_id = d.get("user_id", "u_weekly")
    line_id = d.get("line_id")
    qty = max(1, min(int(d.get("qty") or 1), 99))
    if not line_id:
        return jsonify({"error": "line_id required"}), 400

    with get_conn() as conn:
        conn.execute(
            "UPDATE list_line SET quantity = %s WHERE line_id = %s AND user_id = %s",
            (qty, line_id, user_id))
        cartlib.rebuild_if_exists(conn, user_id)
        return jsonify({"lines": read_list(conn, user_id),
                        "cart": read_cart(conn, user_id)})


@app.post("/api/list/remind")
def api_list_remind():
    """'Remind me' — the free rung. No trust required, no payment."""
    d = request.get_json(force=True)
    user_id = d.get("user_id", "u_weekly")
    with get_conn() as conn:
        conn.execute(
            "UPDATE list_line SET remind_at = "
            "CASE WHEN remind_at IS NULL THEN now() + interval '6 hours' ELSE NULL END "
            "WHERE line_id = %s AND user_id = %s", (d.get("line_id"), user_id))
        return jsonify({"lines": read_list(conn, user_id)})


@app.post("/api/assemble")
def api_assemble():
    """The engine. Renders every outcome and every block reason distinctly."""
    d = request.get_json(force=True)
    user_id = d.get("user_id", "u_weekly")
    text = (d.get("text") or "").strip()
    if not text:
        return jsonify({"error": "empty"}), 400

    with get_conn() as conn:
        extra = list_leaf_ids(conn, user_id)
        a = assemble(conn, user_id, text, embedder(), extra_list=extra)

        # 4.3 — log what we could not serve. The only place the product learns
        # what its vocabulary is missing.
        if a.outcome in ("unresolved", "unserved", "ask_budget"):
            conn.execute(
                "INSERT INTO unserved_log (user_id, phrase, outcome) "
                "VALUES (%s, %s, %s)", (user_id, text, a.outcome))

        payload = {
            "outcome": a.outcome,
            "message": a.message,
            "notes": a.notes,
            "suggestion_blocked": a.suggestion_blocked,
            "occasion": ({"name": a.occasion.canonical_name,
                          "kind": a.occasion.kind,
                          "match_kind": a.occasion.match_kind}
                         if a.occasion else None),
            "budget": ({"rupees": a.budget.rupees, "raw": a.budget.raw}
                       if a.budget and a.budget.stated else None),
            "total": rupees(a.total_paise),
            "headroom": rupees(a.headroom_paise),
            "items": [{
                "leaf_id": i.leaf_id, "leaf_name": i.leaf_name, "l1": i.l1,
                "have": i.have, "price": rupees(i.price_paise),
                "strength": round(i.strength, 2),
            } for i in a.items],
            "suggestion": None,
        }

        if a.suggestion:
            s = a.suggestion
            payload["suggestion"] = {
                "leaf_id": s.leaf_id, "leaf_name": s.leaf_name, "l1": s.l1,
                "price": rupees(s.price_paise),
                "same_l1": s.same_l1,
                "reason_code": s.reason_code,
                # Cached, never generated at request time.
                "copy": get_copy(conn, s.leaf_id, s.leaf_name, s.reason_code),
                "products": products_for(conn, s.leaf_id),
            }
        return jsonify(payload)


@app.post("/api/suggestion/accept")
def api_suggestion_accept():
    """The suggestion is opt-in: it only enters the list when ticked."""
    d = request.get_json(force=True)
    user_id, leaf_id = d.get("user_id", "u_weekly"), d.get("leaf_id")
    with get_conn() as conn:
        row = conn.execute("SELECT leaf_name FROM leaf WHERE leaf_id = %s",
                           (leaf_id,)).fetchone()
        if row:
            conn.execute(
                "INSERT INTO list_line (user_id, leaf_id, raw_text, source, ticked) "
                "VALUES (%s, %s, %s, 'suggestion', TRUE)",
                (user_id, leaf_id, row[0]))
            conn.execute(
                "UPDATE suggestion_log SET accepted = TRUE "
                "WHERE suggestion_id = (SELECT max(suggestion_id) FROM suggestion_log "
                "WHERE user_id = %s AND leaf_id = %s)", (user_id, leaf_id))
        return jsonify({"lines": read_list(conn, user_id)})


@app.post("/api/chat")
def api_chat():
    """The chat-first surface. One live classification call per message.

    Everything the reply asserts is composed from what the deterministic layer
    actually did, so the bot cannot report an action it did not take.
    """
    d = request.get_json(force=True)
    user_id = d.get("user_id", "u_weekly")
    text = (d.get("text") or "").strip()
    if not text:
        return jsonify({"error": "empty"}), 400

    with get_conn() as conn:
        result = chatlib.respond(conn, user_id, text, embedder=embedder())
        result["lines"] = read_list(conn, user_id)
        result["cart"] = read_cart(conn, user_id)
        return jsonify(result)


@app.get("/api/chat/history")
def api_chat_history():
    user_id = request.args.get("user_id", "u_weekly")
    with get_conn() as conn:
        return jsonify({"turns": chatlib.history(conn, user_id)})


@app.post("/api/chat/reset")
def api_chat_reset():
    d = request.get_json(force=True)
    user_id = d.get("user_id", "u_weekly")
    with get_conn() as conn:
        for t in ("chat_turn", "cart_line", "cart_omission", "cart_state",
                  "list_line", "occasion_draft", "delivery_slot",
                  "order_payment", "list_proposal"):
            conn.execute(f"DELETE FROM {t} WHERE user_id = %s", (user_id,))
        return jsonify({"ok": True, "lines": [], "cart": None})


@app.get("/api/proposal")
def api_proposal_get():
    """Recovers a pending tick list on page load/refresh — same role
    /api/occasion/draft plays for the Phase 8 wizard. Returns null when
    nothing is awaiting a decision."""
    with get_conn() as conn:
        return jsonify({"proposal": proposallib.get(
            conn, request.args.get("user_id", "u_weekly"))})


@app.get("/api/debug/need-plan")
def api_debug_need_plan():
    """§27 — the pipeline trace for a turn, as JSON.

    Reads need_plan_log, which records every stage: the query, what the model
    understood, the need groups and their concepts, every retrieval attempt
    with its scores and matching tier, and what finally survived. Without it,
    "the assistant gave a bad answer" is one symptom with seven possible
    causes (bad expansion, weak enrichment, wrong floor, category filter,
    missing context, bad ranking, a fallback overriding a good result), and
    telling them apart means guessing.

    DEVELOPMENT ONLY, and gated on it. `DEBUG_ROUTES=1` must be set in the
    environment; the deployed service does not set it, so this returns 404
    there. Internal reasoning is not something a shopper is shown (§4), and
    the log holds raw model output.
    """
    if p1config.env("DEBUG_ROUTES") != "1":
        abort(404)
    user_id = request.args.get("user_id")
    limit = min(int(request.args.get("limit", 5)), 50)
    with get_conn() as conn:
        if user_id:
            rows = conn.execute(
                "SELECT plan_id, query, intent_type, plan_source, context, "
                "commerce_relevance, need_groups, retrieval, final_leaf_ids, "
                "outcome, ms, created_at FROM need_plan_log "
                "WHERE user_id = %s ORDER BY plan_id DESC LIMIT %s",
                (user_id, limit)).fetchall()
        else:
            rows = conn.execute(
                "SELECT plan_id, query, intent_type, plan_source, context, "
                "commerce_relevance, need_groups, retrieval, final_leaf_ids, "
                "outcome, ms, created_at FROM need_plan_log "
                "ORDER BY plan_id DESC LIMIT %s", (limit,)).fetchall()
    cols = ("plan_id", "query", "intent_type", "plan_source", "context",
            "commerce_relevance", "need_groups", "retrieval", "final_leaf_ids",
            "outcome", "ms", "created_at")
    return jsonify({"plans": [
        {c: (v.isoformat() if c == "created_at" and v else v)
         for c, v in zip(cols, r)} for r in rows]})


@app.post("/api/proposal/commit")
def api_proposal_commit():
    """Write the ticked items, discard the rest.

    `leaf_ids` says WHICH of the offered items to keep, never what was
    offered — `proposal.commit()` intersects with the stored proposal, so a
    client naming a leaf that was never proposed cannot write it. Same rule
    /api/slots/select follows for delivery slots: the surface picks from
    the offer, it does not define the offer.

    Omitting `leaf_ids` commits everything, matching
    /api/occasion/draft/commit's default.
    """
    d = request.get_json(force=True)
    user_id = d.get("user_id", "u_weekly")
    leaf_ids = d.get("leaf_ids")
    with get_conn() as conn:
        committed = proposallib.commit(conn, user_id, leaf_ids)
        if committed is None:
            return jsonify({"error": "no pending proposal"}), 400
        # The cart is a view of the list, not a separate document (G5).
        cartlib.rebuild_if_exists(conn, user_id)
        return jsonify({
            "committed": len(committed),
            "items": committed,
            "lines": read_list(conn, user_id),
            "cart": read_cart(conn, user_id),
        })


@app.get("/api/occasion/draft")
def api_occasion_draft_get():
    """Lets the surface recover a pending wizard on page load/refresh —
    chat.py's own turn-by-turn payload already carries this during an
    active conversation, this is only for re-hydrating cold."""
    user_id = request.args.get("user_id", "u_weekly")
    with get_conn() as conn:
        draft = draftlib.get_draft(conn, user_id)
        if not draft:
            return jsonify({"draft": None})
        occ = draftlib._occ_for(conn, draft["occasion_id"])
        return jsonify({"draft": {
            "stage": draft["stage"],
            "occasion_name": occ.canonical_name if occ else None,
            "quantity_unit_label": occ.quantity_unit_label if occ else None,
            "budget_paise": draft["budget_paise"],
            "quantity_n": draft["quantity_n"],
            "items": draft["draft_items"],
            "excluded_for_budget": draft["excluded_for_budget"],
        }})


@app.post("/api/occasion/draft/commit")
def api_occasion_draft_commit():
    """The one place a clarify-then-draft wizard (phase8/draft.py) ever
    writes to list_line -- nothing lands there during the conversation
    itself, that's the whole point of it being a DRAFT. `leaf_ids`, if
    given, commits only that subset (the per-item checkbox UI the plan
    deferred); omitted, every item currently in draft_items commits."""
    d = request.get_json(force=True)
    user_id = d.get("user_id", "u_weekly")
    leaf_ids = d.get("leaf_ids")
    with get_conn() as conn:
        draft = draftlib.get_draft(conn, user_id)
        if not draft:
            return jsonify({"error": "no pending draft"}), 400
        items = draft["draft_items"]
        if leaf_ids is not None:
            keep = set(leaf_ids)
            items = [i for i in items if i["leaf_id"] in keep]
        for i in items:
            conn.execute(
                "INSERT INTO list_line (user_id, leaf_id, raw_text, source) "
                "VALUES (%s,%s,%s,'occasion')",
                (user_id, i["leaf_id"], i["leaf_name"]))
        conn.execute("DELETE FROM occasion_draft WHERE user_id = %s", (user_id,))
        cartlib.rebuild_if_exists(conn, user_id)
        return jsonify({
            "committed": len(items),
            "lines": read_list(conn, user_id),
            "cart": read_cart(conn, user_id),
        })


def read_cart(conn, user_id: str):
    """The persisted cart, or None if one has not been built."""
    rows = conn.execute(
        """
        SELECT l.leaf_id, l.leaf_name, l.l1, p.product_id, p.name, p.brand,
               p.quantity, cl.price_paise, cl.rating, p.rating_count,
               p.provenance, p.price_provenance, cl.reason, cl.qty,
               p.mrp_paise, p.image_ref
        FROM cart_line cl
        JOIN leaf l USING (leaf_id) JOIN product p USING (product_id)
        WHERE cl.user_id = %s ORDER BY cl.cart_line_id
        """, (user_id,)).fetchall()
    if not rows:
        return None
    om = conn.execute(
        "SELECT co.reason, l.leaf_name FROM cart_omission co "
        "JOIN leaf l USING (leaf_id) WHERE co.user_id = %s", (user_id,)).fetchall()
    lines = [{
        "leaf_id": r[0], "leaf_name": r[1], "l1": r[2], "product_id": r[3],
        "product_name": r[4], "brand": r[5], "quantity": r[6],
        "price": round(r[7] / 100), "rating": float(r[8]) if r[8] else None,
        "rating_count": r[9], "provenance": r[10], "price_provenance": r[11],
        "rating_provenance": "SYNTHETIC", "reason": r[12], "qty": r[13],
        "line_total": round(r[7] * r[13] / 100),
        "mrp": rupees(r[14]) if r[14] and r[14] > r[7] else None,
        "image_ref": r[15],
    } for r in rows]
    items_total = sum(l["line_total"] for l in lines)
    return {
        "lines": lines,
        "total": items_total,
        "downgrades": sum(1 for l in lines if l["reason"] == "downgraded_for_budget"),
        "picked": sum(1 for l in lines if l["reason"] == "user_picked"),
        "omitted": [{"reason": o[0], "leaf_name": o[1]} for o in om],
        "bill": bill_for(lines, items_total),
        "delivery": read_delivery(conn, user_id),
        "payment": read_payment(conn, user_id),
    }


# Illustrative, like every other number on a product. Kept as named constants
# rather than scattered literals so the checkout screen and any future
# free-delivery nudge cannot quote different thresholds at the same shopper.
DELIVERY_CHARGE = 30
FREE_DELIVERY_OVER = 199
HANDLING_CHARGE = 9
SMALL_CART_CHARGE = 20
SMALL_CART_UNDER = 99


def bill_for(lines: list[dict], items_total: int) -> dict:
    """The checkout breakdown.

    Every fee here is invented — there is no real Blinkit pricing to copy and
    guessing at one would be worse than saying so. The screen labels the whole
    block illustrative rather than badging four lines individually.
    """
    mrp_total = sum((l.get("mrp") or l["price"]) * l["qty"] for l in lines)
    saved = max(0, mrp_total - items_total)
    delivery = 0 if items_total >= FREE_DELIVERY_OVER else DELIVERY_CHARGE
    small_cart = SMALL_CART_CHARGE if 0 < items_total < SMALL_CART_UNDER else 0
    return {
        "items_total": items_total,
        "items_mrp": mrp_total,
        "saved": saved,
        "delivery": delivery,
        "handling": HANDLING_CHARGE if lines else 0,
        "small_cart": small_cart,
        "small_cart_under": SMALL_CART_UNDER,
        "grand_total": items_total + delivery
                       + (HANDLING_CHARGE if lines else 0) + small_cart,
        "free_delivery_over": FREE_DELIVERY_OVER,
        "to_free_delivery": max(0, FREE_DELIVERY_OVER - items_total),
        "illustrative": True,
    }


@app.post("/api/list/reminder")
def api_list_reminder():
    """A reminder for the WHOLE list.

    Reminding someone about one of fourteen items is noise; the useful unit is
    the shop. Per-item `remind_at` still exists for the widget's free rung.
    """
    d = request.get_json(force=True)
    user_id = d.get("user_id", "u_weekly")
    when = d.get("when")                     # ISO string, or null to clear
    with get_conn() as conn:
        if not when:
            conn.execute("DELETE FROM list_reminder WHERE user_id = %s",
                         (user_id,))
            return jsonify({"reminder": None})
        conn.execute(
            "INSERT INTO list_reminder (user_id, remind_at, label) "
            "VALUES (%s, %s, %s) ON CONFLICT (user_id) DO UPDATE SET "
            "remind_at = EXCLUDED.remind_at, label = EXCLUDED.label",
            (user_id, when, d.get("label")))
        return jsonify({"reminder": read_reminder(conn, user_id)})


def read_reminder(conn, user_id: str):
    row = conn.execute(
        "SELECT remind_at, label FROM list_reminder WHERE user_id = %s",
        (user_id,)).fetchone()
    return {"remind_at": row[0].isoformat(), "label": row[1]} if row else None


@app.get("/api/list/reminder")
def api_list_reminder_get():
    with get_conn() as conn:
        return jsonify({"reminder": read_reminder(
            conn, request.args.get("user_id", "u_weekly"))})


@app.post("/api/cart/pick")
def api_cart_pick():
    """Choose a specific product and quantity for one list item.

    The item leaves the list and joins the cart as `user_picked`, which the
    auto-builder then treats as fixed — see `cart.persist()` for why that
    distinction has to exist in the data rather than in the UI.
    """
    d = request.get_json(force=True)
    user_id = d.get("user_id", "u_weekly")
    product_id = d.get("product_id")
    qty = max(1, min(int(d.get("qty") or 1), 99))
    if not product_id:
        return jsonify({"error": "product_id required"}), 400

    with get_conn() as conn:
        row = conn.execute(
            "SELECT leaf_id, price_paise, rating FROM product WHERE product_id = %s",
            (product_id,)).fetchone()
        if not row:
            return jsonify({"error": "no such product"}), 404
        leaf_id, price, rating = row

        conn.execute(
            "INSERT INTO cart_line (user_id, leaf_id, product_id, price_paise, "
            "qty, rating, reason) VALUES (%s,%s,%s,%s,%s,%s,'user_picked') "
            "ON CONFLICT (user_id, leaf_id) DO UPDATE SET "
            "product_id = EXCLUDED.product_id, price_paise = EXCLUDED.price_paise, "
            "qty = EXCLUDED.qty, rating = EXCLUDED.rating, reason = 'user_picked'",
            (user_id, leaf_id, product_id, price, qty, rating))

        # TICK it, do not remove it. The row already has a check mark, and
        # deciding what to buy for something is exactly what that check mark
        # means — deleting the line would make the list shrink as the shop
        # progresses, so the shopper loses the record of what they set out for.
        #
        # An UNRECOGNISED line has no leaf_id, so it cannot be matched by
        # category; the caller passes the line_id it came from instead.
        line_id = d.get("line_id")
        if line_id:
            conn.execute(
                "UPDATE list_line SET ticked = TRUE "
                "WHERE user_id = %s AND line_id = %s", (user_id, line_id))
        else:
            conn.execute(
                "UPDATE list_line SET ticked = TRUE "
                "WHERE user_id = %s AND leaf_id = %s", (user_id, leaf_id))
        cartlib.rebuild_if_exists(conn, user_id)
        return jsonify({"lines": read_list(conn, user_id),
                        "cart": read_cart(conn, user_id)})


@app.post("/api/cart/qty")
def api_cart_qty():
    """Stepper on a cart line. Zero removes it.

    Changing a quantity marks the line `user_picked`: the shopper has now had
    an opinion about it, and a later rebuild must not quietly reset the count
    to the one the builder chose.
    """
    d = request.get_json(force=True)
    user_id = d.get("user_id", "u_weekly")
    leaf_id = d.get("leaf_id")
    qty = int(d.get("qty") or 0)
    if not leaf_id:
        return jsonify({"error": "leaf_id required"}), 400

    with get_conn() as conn:
        if qty <= 0:
            conn.execute("DELETE FROM cart_line WHERE user_id = %s "
                         "AND leaf_id = %s", (user_id, leaf_id))
        else:
            conn.execute(
                "UPDATE cart_line SET qty = %s, reason = 'user_picked' "
                "WHERE user_id = %s AND leaf_id = %s",
                (min(qty, 99), user_id, leaf_id))
        # A changed total invalidates any existing payment claim — see
        # cartlib.rebuild_if_exists() for the same rule applied to list
        # mutations; this route changes cart_line directly and never goes
        # through that function, so it needs its own copy of the guard.
        conn.execute("DELETE FROM order_payment WHERE user_id = %s", (user_id,))
        return jsonify({"cart": read_cart(conn, user_id),
                        "lines": read_list(conn, user_id)})


@app.get("/api/cart")
def api_cart():
    user_id = request.args.get("user_id", "u_weekly")
    with get_conn() as conn:
        return jsonify({"cart": read_cart(conn, user_id)})


_PAYMENT_METHODS = {"upi", "card", "cod"}


@app.post("/api/payment/confirm")
def api_payment_confirm():
    """Illustrative only (see phase9/schema_phase9.sql) — a method CHOICE,
    never a payment form. `amount_paise` is always computed HERE from the
    live cart, never accepted from the client, same "deterministic decides"
    boundary as every price/product decision elsewhere in this app: the
    surface cannot assert a number the server didn't itself compute.
    """
    d = request.get_json(force=True)
    user_id = d.get("user_id", "u_weekly")
    method = d.get("method")
    if method not in _PAYMENT_METHODS:
        return jsonify({"error": "unknown method"}), 400

    with get_conn() as conn:
        cart = read_cart(conn, user_id)
        if not cart or not cart["lines"]:
            return jsonify({"error": "cart is empty"}), 400
        amount_paise = cart["bill"]["grand_total"] * 100
        conn.execute(
            "INSERT INTO order_payment (user_id, method, amount_paise) "
            "VALUES (%s,%s,%s) ON CONFLICT (user_id) DO UPDATE SET "
            "method = EXCLUDED.method, amount_paise = EXCLUDED.amount_paise, "
            "paid_at = now()",
            (user_id, method, amount_paise))
        return jsonify({"cart": read_cart(conn, user_id)})


@app.get("/api/storefront")
def api_storefront():
    """Everything the browse-first home needs, in one call.

    The home screen is a shop window, so it loads once and does not chatter:
    a page that fires six requests to paint itself feels slow no matter how
    quick each one is.

    "Frequently bought" is drawn from the persona's own history rather than a
    global popularity table — this catalogue has no purchase volume to rank
    by, and inventing one would be a fabrication with no badge to carry it.
    A cold-start persona gets the ubiquitous staples instead, which is the
    honest fallback rather than an empty shelf.
    """
    user_id = request.args.get("user_id", "u_weekly")
    with get_conn() as conn:
        l1s = conn.execute(
            """
            SELECT l.l1, count(*) AS n,
                   (SELECT p.image_ref FROM product p
                     WHERE p.leaf_id IN (SELECT leaf_id FROM leaf x
                                          WHERE x.l1 = l.l1)
                       AND p.image_ref LIKE 'http%%'
                     LIMIT 1)
            FROM leaf l GROUP BY l.l1 ORDER BY n DESC
            """).fetchall()

        owned = conn.execute(
            """
            SELECT l.l1, count(*) FROM persona_history h
            JOIN leaf l USING (leaf_id) WHERE h.user_id = %s
            GROUP BY l.l1 ORDER BY 2 DESC LIMIT 3
            """, (user_id,)).fetchall()
        if not owned:
            owned = conn.execute(
                "SELECT l1, count(*) FROM leaf WHERE ubiquitous "
                "GROUP BY 1 ORDER BY 2 DESC LIMIT 3").fetchall()

        groups = []
        for l1, n in owned:
            leaves = conn.execute(
                "SELECT leaf_id, leaf_name FROM leaf WHERE l1 = %s "
                "ORDER BY leaf_name LIMIT 8", (l1,)).fetchall()
            groups.append({
                "l1": l1, "n": n,
                "leaves": [{"leaf_id": x[0], "leaf_name": x[1]} for x in leaves],
            })

    return jsonify({
        "eta_minutes": 10,
        "categories": [{"l1": r[0], "leaves": r[1], "image_ref": r[2]}
                       for r in l1s],
        "frequently_bought": groups,
        "free_delivery_over": 199,
    })


@app.get("/api/category/<path:l1>/leaves")
def api_category_leaves(l1: str):
    """The leaves inside one L1 — the browse screen's left-hand rail."""
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT l.leaf_id, l.leaf_name,
                   (SELECT p.image_ref FROM product p WHERE p.leaf_id = l.leaf_id
                     AND p.image_ref LIKE 'http%%' LIMIT 1),
                   (SELECT count(*) FROM product p WHERE p.leaf_id = l.leaf_id)
            FROM leaf l WHERE l.l1 = %s ORDER BY l.leaf_name
            """, (l1,)).fetchall()
    return jsonify({"l1": l1, "leaves": [
        {"leaf_id": r[0], "leaf_name": r[1], "image_ref": r[2], "products": r[3]}
        for r in rows]})


@app.get("/api/leaf/<int:leaf_id>/browse")
def api_leaf_browse(leaf_id: int):
    """Everything stocked in one category, best-rated first.

    Separate from `/products` because that one feeds the suggestion tile and
    deliberately shows three; browsing a category to choose is a different job
    and wants the whole shelf.
    """
    limit = max(1, min(int(request.args.get("limit", 24)), 60))
    with get_conn() as conn:
        return jsonify({"products": products_for(conn, leaf_id, limit=limit)})


@app.get("/api/search")
def api_search():
    """Free-text product search, for list items the resolver did NOT recognise.

    An unrecognised line still names something the shopper wants — "cheery",
    "boat ear bud", a brand nobody seeded. Refusing to let them browse it just
    because the taxonomy has no leaf for it makes the honest failure
    (§7.1's 'unresolved') feel like a dead end.

    So this deliberately does NOT resolve to a category. It searches product
    names, brands and category names directly and shows whatever comes back,
    ranked by trigram similarity. If nothing matches, it says so rather than
    padding the results with near-misses — the same discipline the resolver
    uses when it declines to guess.
    """
    q = (request.args.get("q") or "").strip()
    limit = max(1, min(int(request.args.get("limit", 24)), 60))
    if not q:
        return jsonify({"query": q, "products": []})

    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT p.product_id, p.name, p.brand, p.quantity, p.price_paise,
                   p.provenance, p.price_provenance, p.image_ref, p.source_url,
                   p.rating, p.rating_count, p.mrp_paise,
                   (SELECT count(*) FROM product q WHERE q.leaf_id = p.leaf_id),
                   p.leaf_id, l.leaf_name,
                   GREATEST(similarity(p.name, %(q)s),
                            similarity(COALESCE(p.brand, ''), %(q)s),
                            similarity(l.leaf_name, %(q)s)) AS score
            FROM product p JOIN leaf l USING (leaf_id)
            WHERE p.name ILIKE %(like)s
               OR COALESCE(p.brand, '') ILIKE %(like)s
               OR l.leaf_name ILIKE %(like)s
               OR similarity(p.name, %(q)s) >= 0.25
               OR similarity(l.leaf_name, %(q)s) >= 0.25
            ORDER BY score DESC, p.rating DESC NULLS LAST,
                     p.price_paise, p.product_id
            LIMIT %(limit)s
            """, {"q": q, "like": f"%{q}%", "limit": limit}).fetchall()

    return jsonify({
        "query": q,
        "products": [dict(_product_json(r), leaf_name=r[14],
                          match=round(float(r[15]), 2)) for r in rows],
    })


@app.get("/api/leaf/<int:leaf_id>/products")
def api_leaf_products(leaf_id: int):
    with get_conn() as conn:
        return jsonify({"products": products_for(conn, leaf_id, limit=6)})


def _slots_for(seed: int) -> list[dict]:
    """The seeded slots available for this seed — the single source both
    /api/slots (what to show) and /api/slots/select (what to accept) derive
    from, so a selection can never be accepted that wasn't actually offered.
    """
    import datetime
    rng = random.Random(seed)
    out = []
    
    now = datetime.datetime.now()
    available_hours = [8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]
    
    for i in range(7):
        current_date = now + datetime.timedelta(days=i)
        day_key = current_date.strftime("%Y-%m-%d")
        
        if i == 0:
            day_label = "Today, " + current_date.strftime("%d %b")
        elif i == 1:
            day_label = "Tomorrow, " + current_date.strftime("%d %b")
        else:
            day_label = current_date.strftime("%A, %d %b")
            
        for hour in available_hours:
            if i == 0 and hour <= now.hour:
                continue # Skip past hours today
                
            if rng.random() > 0.35:            # unavailable hours simply absent
                period = "AM" if hour < 12 else "PM"
                time_label = f"{hour % 12 or 12} {period}"
                out.append({
                    "day": day_key, "day_label": day_label,
                    "hour": hour, "hour_label": time_label,
                    "minute": 0, "time_label": time_label,
                    "label": f"{day_label} - {time_label}",
                })
    return out


def read_delivery(conn, user_id: str) -> dict | None:
    row = conn.execute(
        "SELECT label FROM delivery_slot WHERE user_id = %s", (user_id,)
    ).fetchone()
    return {"label": row[0]} if row else None


def read_payment(conn, user_id: str) -> dict | None:
    row = conn.execute(
        "SELECT method, amount_paise, paid_at FROM order_payment "
        "WHERE user_id = %s", (user_id,)).fetchone()
    return ({"method": row[0], "amount": rupees(row[1]),
            "paid_at": row[2].isoformat()} if row else None)


@app.get("/api/slots")
def api_slots():
    """Schedule delivery (Phase 9 — was a wireframe; see vault/
    05-decisions.md D15 for why it's real now). Slots render or they do
    not; the constraint is enforced by what is offered, never explained.
    """
    seed = int(request.args.get("seed", 42))
    user_id = request.args.get("user_id", "u_weekly")
    with get_conn() as conn:
        selected = read_delivery(conn, user_id)
    return jsonify({
        "slots": _slots_for(seed),
        "remedy": "If the timeframe is available, the product will be delivered.",
        "selected": selected["label"] if selected else None,
    })


@app.post("/api/slots/select")
def api_slots_select():
    """`label: null` clears (back to instant/10-minute delivery). Otherwise
    the label must actually be one of THIS seed's currently offered slots —
    never trust a client-sent label, same "deterministic decides" boundary
    resolve() and build_draft()'s budget filter already enforce elsewhere.
    """
    d = request.get_json(force=True)
    user_id = d.get("user_id", "u_weekly")
    seed = int(d.get("seed") or 42)
    label = d.get("label")

    with get_conn() as conn:
        if label is None:
            conn.execute("DELETE FROM delivery_slot WHERE user_id = %s", (user_id,))
        else:
            if label not in {s["label"] for s in _slots_for(seed)}:
                return jsonify({"error": "not an offered slot"}), 400
            conn.execute(
                "INSERT INTO delivery_slot (user_id, label) VALUES (%s, %s) "
                "ON CONFLICT (user_id) DO UPDATE SET "
                "label = EXCLUDED.label, selected_at = now()",
                (user_id, label))
        return jsonify({"delivery": read_delivery(conn, user_id)})


@app.get("/api/debug/state")
def api_debug_state():
    """Everything the demo needs to prove it is not cherry-picked."""
    with get_conn() as conn:
        unserved = [{"phrase": r[0], "outcome": r[1], "n": r[2]}
                    for r in conn.execute(
                        "SELECT phrase, outcome, count(*) FROM unserved_log "
                        "GROUP BY 1,2 ORDER BY 3 DESC LIMIT 10").fetchall()]
        adj = conn.execute(
            "SELECT count(*) FILTER (WHERE NOT same_l1), "
            "count(*) FILTER (WHERE same_l1 AND NOT same_l2), "
            "count(*) FILTER (WHERE same_l2), count(*) FROM suggestion_log"
        ).fetchone()
        abst = conn.execute("SELECT count(*) FROM abstention_log").fetchone()[0]
    return jsonify({
        "unserved_log": unserved,
        "adjacency": {"cross_l1": adj[0], "same_l1": adj[1],
                      "same_l2": adj[2], "total": adj[3]},
        "abstentions": abst,
    })


def preflight() -> bool:
    """6.3 — a clear error at the top, not a stack trace 200 lines in."""
    try:
        with get_conn() as conn:
            # Extensions first. Locally build/setup_db.py already created
            # these, but a FRESH deployed database has neither — and
            # schema_phase4 onwards depend on both (leaf_embedding is
            # VECTOR(384); phase10's alias index is gin_trgm_ops). Without
            # this a clean deploy fails on its first CREATE INDEX with a
            # message that says nothing about extensions.
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            conn.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
            conn.execute((HERE / "schema_phase4.sql").read_text(encoding="utf-8"))
            # Phase 6 adds the chat/cart tables and product ratings. Applied
            # here too so a cold start needs one command, not three.
            conn.execute((MVP / "phase6" / "schema_phase6.sql")
                         .read_text(encoding="utf-8"))
            # Phase 7 adds the live-fallback and pivot audit-log tables.
            conn.execute((MVP / "phase7" / "schema_phase7.sql")
                         .read_text(encoding="utf-8"))
            # Phase 8 adds the clarify-then-draft occasion columns and tables.
            conn.execute((MVP / "phase8" / "schema_phase8.sql")
                         .read_text(encoding="utf-8"))
            # Phase 9 adds delivery-slot selection and illustrative payment.
            conn.execute((MVP / "phase9" / "schema_phase9.sql")
                         .read_text(encoding="utf-8"))
            # Phase 10 adds the category-alias table for browsing a section.
            # Creating it here keeps a cold start to one command; the ROWS
            # come from phase10/load_categories.py, which is a build step
            # (G13 — never patch that table live).
            conn.execute((MVP / "phase10" / "schema_phase10.sql")
                         .read_text(encoding="utf-8"))
            # Phase 11 adds the pending-proposal table — items offered to
            # the shopper but not yet written to their list.
            conn.execute((MVP / "phase11" / "schema_phase11.sql")
                         .read_text(encoding="utf-8"))
            # Phase 12 adds inferred search metadata (leaf_enrichment) and the
            # need-engine trace log. The TABLE is created here; the ROWS come
            # from phase12/enrich_leaves.py, a build step — same split as
            # Phase 10's category_alias. An empty leaf_enrichment is a
            # supported state: retrieval simply loses its inferred tiers and
            # falls back to the deterministic ones.
            conn.execute((MVP / "phase12" / "schema_phase12.sql")
                         .read_text(encoding="utf-8"))
            leaves, = conn.execute("SELECT count(*) FROM leaf").fetchone()
            occ, = conn.execute(
                "SELECT count(*) FROM occasion WHERE servable").fetchone()
            copy, = conn.execute("SELECT count(*) FROM nudge_copy").fetchone()
    except Exception as exc:
        print(f"  FAIL  cannot reach Postgres: {type(exc).__name__}: {exc}")
        print("        Is the container up? docker ps --filter name=discovery-engine-pg")
        return False
    if not (leaves and occ and copy):
        print(f"  FAIL  Phase 4 needs Phases 1-3 "
              f"(leaves={leaves}, servable occasions={occ}, copy rows={copy})")
        return False
    print(f"  ok    {leaves} leaves · {occ} servable occasions · {copy} copy rows")
    return True


def lan_ip() -> str | None:
    """This machine's address on the local network.

    Opening a UDP socket toward a public address makes the OS pick the
    interface it would actually route through — no packet is sent. Reading
    hostname resolution instead returns 127.0.0.1 on many Windows setups,
    which is exactly the answer that does not help here.
    """
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        return ip if not ip.startswith("127.") else None
    except Exception:
        return None
    finally:
        s.close()


if __name__ == "__main__":
    import os

    print("MVP Phase 4 — surfaces")
    if not preflight():
        sys.exit(1)

    # 0.0.0.0 binds every interface, so phones on the same Wi-Fi can reach it.
    # Override with MVP_HOST=127.0.0.1 to go back to this machine only.
    host = os.environ.get("MVP_HOST", "0.0.0.0")
    port = int(os.environ.get("MVP_PORT", "8700"))

    print(f"  this machine : http://localhost:{port}")
    if host == "0.0.0.0":
        ip = lan_ip()
        if ip:
            print(f"  same Wi-Fi   : http://{ip}:{port}")
        else:
            print("  same Wi-Fi   : no LAN address found — is this machine online?")
        print()
        print("  NOTE: reachable by anything on this network, with no login.")
        print("        It is a prototype on a home Wi-Fi, not a public server.")
        print("        Windows may prompt to allow Python through the firewall —")
        print("        allow it for Private networks only.")

    app.run(host=host, port=port, debug=False)
