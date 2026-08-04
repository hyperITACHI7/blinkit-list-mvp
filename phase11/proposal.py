"""Phase 11 — a set of proposed items, held until the shopper ticks some.

One function stores, one reads, one commits. There is deliberately no state
machine here: `phase8/draft.py` is the multi-turn wizard and it intercepts
every following turn, which is right for a wizard and wrong for "here's a
list, tick what you want". A proposal is inert -- storing one changes
nothing about how the next message routes.

The commit path never trusts the client's leaf_ids. It intersects them with
what the server itself proposed, the same discipline
`phase4/app.py:/api/slots/select` uses for delivery slots: the surface may
say which of the offered things it wants, never what the offer was.
"""

from __future__ import annotations

import json

VALID_KINDS = ("occasion", "live_fallback", "category", "need_plan")


def _item(leaf_id: int, leaf_name: str, **extra) -> dict:
    return {"leaf_id": leaf_id, "leaf_name": leaf_name, **extra}


def store(conn, user_id: str, kind: str, items: list[dict],
          title: str | None = None) -> list[dict]:
    """Replace any pending proposal with this one. Returns what was stored
    so the caller can put it straight in its reply payload.

    Items with no leaf_id are dropped: the shopper cannot tick something
    onto their list that the taxonomy could not place, and offering it
    would be offering to write a row the cart builder can never use.
    """
    if kind not in VALID_KINDS:
        raise ValueError(f"unknown proposal kind {kind!r}")
    clean, seen = [], set()
    for i in items:
        lid = i.get("leaf_id")
        if lid is None or lid in seen:
            continue
        seen.add(lid)
        # `need` and `priority` carry the Phase 12 need-group an item came
        # from, so the picker can show one tick list under several headings
        # instead of a flat wall. Both are optional and every earlier kind
        # simply omits them, which is why this stayed an allow-list rather
        # than becoming a passthrough: an unknown key is still dropped.
        clean.append(_item(lid, i.get("leaf_name") or "",
                           **{k: v for k, v in i.items()
                              if k in ("l1", "l2", "unit_qty",
                                       "need", "priority")}))
    if not clean:
        clear(conn, user_id)
        return []
    conn.execute(
        "INSERT INTO list_proposal (user_id, kind, title, items) "
        "VALUES (%s,%s,%s,%s) ON CONFLICT (user_id) DO UPDATE SET "
        "kind = EXCLUDED.kind, title = EXCLUDED.title, "
        "items = EXCLUDED.items, created_at = now()",
        (user_id, kind, title, json.dumps(clean)))
    return clean


def get(conn, user_id: str) -> dict | None:
    row = conn.execute(
        "SELECT kind, title, items FROM list_proposal WHERE user_id = %s",
        (user_id,)).fetchone()
    if not row:
        return None
    return {"kind": row[0], "title": row[1], "items": row[2] or []}


def clear(conn, user_id: str) -> None:
    conn.execute("DELETE FROM list_proposal WHERE user_id = %s", (user_id,))


def commit(conn, user_id: str, leaf_ids: list[int] | None) -> list[dict] | None:
    """Write the ticked items to list_line. Returns the committed items, or
    None when there was no proposal to act on.

    `leaf_ids=None` means "all of them" -- the same default
    /api/occasion/draft/commit already uses. Anything the client names that
    was NOT proposed is silently ignored rather than rejected outright: the
    honest reading of an unknown id is that it isn't part of this offer, and
    a partial commit of the real ones is more useful than failing the lot.
    """
    p = get(conn, user_id)
    if p is None:
        return None
    items = p["items"]
    if leaf_ids is not None:
        keep = {int(x) for x in leaf_ids}
        items = [i for i in items if i["leaf_id"] in keep]
    for i in items:
        conn.execute(
            "INSERT INTO list_line (user_id, leaf_id, raw_text, source) "
            "VALUES (%s,%s,%s,%s)",
            (user_id, i["leaf_id"], i["leaf_name"],
             "occasion" if p["kind"] == "occasion" else "chat"))
    clear(conn, user_id)
    return items
