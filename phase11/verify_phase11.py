"""Phase 11 — verify that generated items are proposed, not written.

The load-bearing checks here assert an ABSENCE: that `list_line` is still
empty after the assistant has produced a fifteen-item list. That is the
regression this phase exists to prevent, and it is exactly the kind a
future change re-introduces by "helpfully" adding items back.

Runs against Flask's test client, same style as verify_phase9.py.

    python verify_phase11.py
"""

from __future__ import annotations

import sys

import p11config  # noqa: E402  (sys.path wiring: build, phase4, phase6, ...)
import app as flaskapp
import proposal as proposallib
from db import get_conn, record_check

PHASE = "phase11"


class R:
    def __init__(self):
        self.rows = []

    def add(self, name, passed, detail):
        self.rows.append((name, bool(passed), detail))
        print(f"  {'ok  ' if passed else 'FAIL'}  {name}: {detail}")
        return bool(passed)


def _cleanup(conn, user_id):
    for t in ("chat_turn", "cart_line", "cart_omission", "cart_state",
              "list_line", "occasion_draft", "list_proposal",
              "delivery_slot", "order_payment"):
        conn.execute(f"DELETE FROM {t} WHERE user_id = %s", (user_id,))


def main() -> int:
    print("MVP Phase 11 — propose items, commit only what's ticked\n")
    if not flaskapp.preflight():
        return 1
    print()

    c = flaskapp.app.test_client()
    r = R()
    ok = True
    U = "u_verify11"

    with get_conn() as conn:
        _cleanup(conn, U)

        # ---- 1: an occasion writes NOTHING to the list ---------------------
        res = c.post("/api/chat",
                     json={"user_id": U, "text": "what do I need for rajma"}).get_json()
        prop = res["payload"].get("proposal")
        n_list, = conn.execute(
            "SELECT count(*) FROM list_line WHERE user_id=%s", (U,)).fetchone()
        ok &= r.add("an occasion proposes its items and writes none of them",
                    n_list == 0 and prop is not None and len(prop["items"]) > 5,
                    f"list_line rows={n_list} (MUST be 0), "
                    f"{len(prop['items']) if prop else 0} items proposed — "
                    f"the branch used to INSERT every one of these and then "
                    f"announce it, leaving deletion as the only correction")

        # ---- 2: the reply is a sentence, not the list ----------------------
        # The old reply named six items inline and hid the rest behind "and
        # N more". Both halves of that are the complaint.
        #
        # Two names may legitimately still appear and neither is the item
        # list leaking back: the OCCASION name can coincide with a leaf
        # ("rajma" the dish, "Rajma" the bean), and the gap suggestion must
        # name its leaf verbatim -- D5 validates that name against the
        # cache precisely so the copy cannot drift. So the bar is "a
        # couple, not most of them", and no "and N more" tail at all.
        named = [i["leaf_name"] for i in prop["items"]]
        in_reply = [nm for nm in named if nm.lower() in res["reply"].lower()]
        ok &= r.add("the reply no longer carries the item list in prose",
                    len(in_reply) <= 2
                    and len(in_reply) < len(named) / 3
                    and "more" not in res["reply"].lower(),
                    f"reply is {len(res['reply'])} chars and names "
                    f"{len(in_reply)} of {len(named)} items ({in_reply}) — "
                    f"the occasion name and the one suggestion leaf; every "
                    f"other name is in the tick list, where it can be "
                    f"refused individually. Reply: {res['reply']!r}")

        # ---- 3: the proposal survives a page refresh -----------------------
        got = c.get(f"/api/proposal?user_id={U}").get_json()["proposal"]
        ok &= r.add("a pending proposal survives a reload",
                    got is not None and len(got["items"]) == len(prop["items"]),
                    f"GET /api/proposal returns {len(got['items']) if got else 0} "
                    f"items — losing this on refresh would silently discard a "
                    f"decision the shopper was midway through")

        # ---- 4: committing a SUBSET writes exactly that subset -------------
        keep = [i["leaf_id"] for i in prop["items"][:3]]
        d = c.post("/api/proposal/commit",
                   json={"user_id": U, "leaf_ids": keep}).get_json()
        rows = sorted(x[0] for x in conn.execute(
            "SELECT leaf_id FROM list_line WHERE user_id=%s", (U,)).fetchall())
        ok &= r.add("only the ticked items land; the rest are discarded",
                    rows == sorted(keep) and d["committed"] == 3,
                    f"ticked 3 of {len(prop['items'])} -> list_line holds "
                    f"leaf_ids {rows}, expected {sorted(keep)}; the other "
                    f"{len(prop['items']) - 3} are gone, not deferred")

        # ---- 5: the proposal is consumed, and re-committing fails ----------
        after = c.get(f"/api/proposal?user_id={U}").get_json()["proposal"]
        again = c.post("/api/proposal/commit", json={"user_id": U, "leaf_ids": []})
        ok &= r.add("a committed proposal is consumed, not left pending",
                    after is None and again.status_code == 400,
                    f"GET after commit -> {after}, second commit -> "
                    f"{again.status_code} (400: there is nothing left to "
                    f"act on, and saying so beats silently writing zero rows)")

        # ---- 6: the client cannot commit a leaf that was never offered -----
        _cleanup(conn, U)
        c.post("/api/chat", json={"user_id": U, "text": "what do I need for rajma"})
        offered = {i["leaf_id"] for i in
                   proposallib.get(conn, U)["items"]}
        intruder = conn.execute(
            "SELECT leaf_id FROM leaf WHERE NOT (leaf_id = ANY(%s)) LIMIT 1",
            (sorted(offered),)).fetchone()[0]
        first = sorted(offered)[0]
        c.post("/api/proposal/commit",
               json={"user_id": U, "leaf_ids": [first, intruder]})
        got_ids = {x[0] for x in conn.execute(
            "SELECT leaf_id FROM list_line WHERE user_id=%s", (U,)).fetchall()}
        ok &= r.add("a leaf_id that was never proposed cannot be committed",
                    got_ids == {first} and intruder not in got_ids,
                    f"client asked for leaf {first} (offered) AND {intruder} "
                    f"(never offered); list_line got {sorted(got_ids)} — the "
                    f"server intersects with its OWN proposal, same rule "
                    f"/api/slots/select applies to delivery slots")

        # ---- 7: /api/chat/reset clears a pending proposal ------------------
        _cleanup(conn, U)
        c.post("/api/chat", json={"user_id": U, "text": "what do I need for rajma"})
        c.post("/api/chat/reset", json={"user_id": U})
        n_prop, = conn.execute(
            "SELECT count(*) FROM list_proposal WHERE user_id=%s", (U,)).fetchone()
        ok &= r.add("/api/chat/reset clears a pending proposal",
                    n_prop == 0,
                    f"list_proposal rows={n_prop} after reset (must be 0 — a "
                    f"reset persona must not inherit the last one's offer)")

        # ---- 8: a category browse proposes too, and still adds nothing -----
        _cleanup(conn, U)
        res = c.post("/api/chat",
                     json={"user_id": U, "text": "mens clothing"}).get_json()
        prop = res["payload"].get("proposal")
        n_list, = conn.execute(
            "SELECT count(*) FROM list_line WHERE user_id=%s", (U,)).fetchone()
        ok &= r.add("browsing a category offers a tick list, still writing "
                    "nothing",
                    n_list == 0 and prop is not None
                    and prop["kind"] == "category" and len(prop["items"]) > 1,
                    f"kind={prop['kind'] if prop else None}, "
                    f"{len(prop['items']) if prop else 0} items, list_line "
                    f"rows={n_list} — browse never auto-added, but it did "
                    f"render the same unreadable prose list")

        # ---- 9: an article no longer costs you the curated list ------------
        # Found while writing check 10 below: 'what do I need for A birthday
        # party' resolved to nothing while 'THE birthday party' worked, so
        # one article was the difference between a curated list and an
        # AI-suggested guess. _LEADING_POSSESSIVE handled my/the but not
        # a/an. Pinned here because it is invisible until someone phrases
        # a question the way people actually do.
        import engine as enginelib
        art = {p: enginelib.resolve_occasion(conn, p)
               for p in ("what do I need for a birthday party",
                         "what do I need for the birthday party",
                         "what do I need for an office setup")}
        ok &= r.add("a leading article doesn't lose the curated occasion",
                    art["what do I need for a birthday party"] is not None
                    and art["what do I need for a birthday party"].canonical_name
                    == art["what do I need for the birthday party"].canonical_name,
                    "'a birthday party' -> "
                    f"{art['what do I need for a birthday party'].canonical_name}"
                    if art["what do I need for a birthday party"] else
                    "'a birthday party' -> (none)")

        # ---- 10: the Phase 8 draft still honours a leaf_ids subset ---------
        # It always did; pinned here because both flows now share ONE widget,
        # so a change to that widget could silently start sending everything.
        _cleanup(conn, U)
        c.post("/api/chat", json={"user_id": U, "text": "what do I need for a birthday party"})
        c.post("/api/chat", json={"user_id": U, "text": "2000"})
        c.post("/api/chat", json={"user_id": U, "text": "10"})
        draft = c.get(f"/api/occasion/draft?user_id={U}").get_json()["draft"]
        subset = [i["leaf_id"] for i in draft["items"][:2]] if draft else []
        dc = c.post("/api/occasion/draft/commit",
                    json={"user_id": U, "leaf_ids": subset}).get_json()
        d_rows = sorted(x[0] for x in conn.execute(
            "SELECT leaf_id FROM list_line WHERE user_id=%s", (U,)).fetchall())
        ok &= r.add("the Phase 8 draft commit still honours a ticked subset",
                    bool(subset) and d_rows == sorted(subset)
                    and dc.get("committed") == len(subset),
                    f"draft held {len(draft['items']) if draft else 0} items, "
                    f"ticked {len(subset)} -> committed {dc.get('committed')}, "
                    f"list_line {d_rows} (expected {sorted(subset)})")

        _cleanup(conn, U)

        for name, passed, detail in r.rows:
            record_check(conn, PHASE, name, passed, detail)

    passed = sum(1 for _, p, _ in r.rows if p)
    print(f"\n{passed}/{len(r.rows)} checks passed."
          f"{'' if ok else '  ** PHASE 11 NOT COMPLETE **'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
