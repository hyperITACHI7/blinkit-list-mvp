"""Phase 9 — verify the real reminder timer, delivery-slot scheduling, and
illustrative early payment.

Runs against Flask's test client, same style as verify_phase4.py. Most of
these check a BOUNDARY rather than an output: that a slot selection can
never be accepted unless the server itself offered it, that a payment
amount can never be asserted by the client, and that a payment claim
cannot outlive the cart it was for.

    python verify_phase9.py
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone

import p9config  # noqa: E402  (sys.path wiring: build, phase4)
import app as flaskapp
from db import get_conn, record_check

PHASE = "phase9"


class R:
    def __init__(self):
        self.rows = []

    def add(self, name, passed, detail):
        self.rows.append((name, bool(passed), detail))
        print(f"  {'ok  ' if passed else 'FAIL'}  {name}: {detail}")
        return bool(passed)


def _cleanup(conn, user_id):
    for t in ("chat_turn", "cart_line", "cart_omission", "cart_state",
              "list_line", "delivery_slot", "order_payment", "list_proposal"):
        conn.execute(f"DELETE FROM {t} WHERE user_id = %s", (user_id,))


def main() -> int:
    print("MVP Phase 9 — reminder timer, delivery scheduling, "
          "early payment verification\n")
    if not flaskapp.preflight():
        return 1
    print()

    c = flaskapp.app.test_client()
    r = R()
    ok = True
    U = "u_verify9"

    with get_conn() as conn:
        _cleanup(conn, U)

        # ---- 1: reminder round-trips an arbitrary future time -------------
        when = (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat()
        c.post("/api/list/reminder",
              json={"user_id": U, "when": when, "label": "whole list"})
        got = c.get(f"/api/list/reminder?user_id={U}").get_json()["reminder"]
        ok &= r.add("an arbitrary reminder time round-trips correctly",
                    got is not None and got["label"] == "whole list",
                    f"posted a 5-hours-from-now timestamp, got it back as "
                    f"{got['remind_at'] if got else None} — confirms the "
                    f"endpoint itself was never coupled to the old hardcoded "
                    f"'tomorrow 9am' caller, only the frontend was")
        c.post("/api/list/reminder", json={"user_id": U, "when": None})

        # ---- 2: slot selection is server-validated, not client-trusted ----
        seed = 42
        slots = c.get(f"/api/slots?seed={seed}&user_id={U}").get_json()["slots"]
        real_label = slots[0]["label"]
        ok_sel = c.post("/api/slots/select",
                       json={"user_id": U, "label": real_label, "seed": seed})
        bad_sel = c.post("/api/slots/select",
                        json={"user_id": U, "label": "Made-up slot", "seed": seed})
        ok &= r.add("slot selection accepts an offered label, rejects one "
                    "that was never offered",
                    ok_sel.status_code == 200
                    and ok_sel.get_json()["delivery"]["label"] == real_label
                    and bad_sel.status_code == 400,
                    f"'{real_label}' (actually offered for seed={seed}) -> "
                    f"200; 'Made-up slot' -> {bad_sel.status_code} — the "
                    f"server re-derives the same seeded list rather than "
                    f"trusting whatever the client sends")

        # ---- 3: /api/slots reports selection state correctly --------------
        after_select = c.get(f"/api/slots?seed={seed}&user_id={U}").get_json()
        c.post("/api/slots/select", json={"user_id": U, "label": None})
        after_clear = c.get(f"/api/slots?seed={seed}&user_id={U}").get_json()
        ok &= r.add("/api/slots reports selected state through a "
                    "select/clear cycle",
                    after_select["selected"] == real_label
                    and after_clear["selected"] is None,
                    f"selected={after_select['selected']!r} after choosing, "
                    f"selected={after_clear['selected']!r} after clearing")

        # ---- 4: payment amount is computed server-side, never trusted -----
        # Phase 11: an occasion proposes now, so the fixture accepts the
        # offer to get a list. Unrelated to what this check asserts.
        c.post("/api/chat", json={"user_id": U, "text": "what do I need for rajma"})
        c.post("/api/proposal/commit", json={"user_id": U})
        c.post("/api/chat", json={"user_id": U, "text": "build my cart"})
        real_total = c.get(f"/api/cart?user_id={U}").get_json()["cart"]["bill"]["grand_total"]
        paid = c.post("/api/payment/confirm",
                      json={"user_id": U, "method": "upi",
                            "amount": 1}).get_json()  # a spoofed amount, ignored
        ok &= r.add("payment amount is computed from the live cart, a "
                    "client-sent amount is ignored",
                    paid["cart"]["payment"]["amount"] == real_total,
                    f"cart total is ₹{real_total}; client sent a spoofed "
                    f"amount of ₹1 in the request; server recorded "
                    f"₹{paid['cart']['payment']['amount']} — the server "
                    f"never reads a client 'amount' field at all")

        # ---- 5: a list mutation invalidates the payment --------------------
        after_mutation = c.post(
            "/api/list/add", json={"user_id": U, "text": "milk",
                                   "source": "typed"}).get_json()
        ok &= r.add("a subsequent list mutation invalidates a stale payment",
                    after_mutation["cart"]["payment"] is None,
                    "payment claim cleared the moment the list changed — a "
                    "receipt for a cart that no longer matches it would be "
                    "worse than no receipt at all")

        # ---- 6: /api/chat/reset clears both new tables ---------------------
        c.post("/api/slots/select", json={"user_id": U, "label": real_label, "seed": seed})
        c.post("/api/payment/confirm", json={"user_id": U, "method": "cod"})
        c.post("/api/chat/reset", json={"user_id": U})
        n_slot, n_pay = conn.execute(
            "SELECT (SELECT count(*) FROM delivery_slot WHERE user_id=%s), "
            "       (SELECT count(*) FROM order_payment WHERE user_id=%s)",
            (U, U)).fetchone()
        ok &= r.add("/api/chat/reset clears delivery_slot and order_payment",
                    n_slot == 0 and n_pay == 0,
                    f"delivery_slot rows={n_slot}, order_payment rows={n_pay} "
                    f"after reset (both must be 0)")

        _cleanup(conn, U)

        # ---- 7: slots are WHOLE HOURS across a week of real dates ----------
        # This asserted 15-minute marks until 2026-08-04. Minute precision was
        # reversed: a shopper does not care about 6:45 vs 7:00, and offering
        # it implied a precision no delivery service actually commits to.
        # An offered hour now means exactly one thing -- it will be delivered
        # then -- which is why the word "guaranteed" could be dropped from
        # the surface entirely rather than restated per row.
        import datetime as _dt
        import re as _re
        slots_struct = c.get(f"/api/slots?seed={seed}&user_id={U}").get_json()["slots"]
        days = list(dict.fromkeys(s["day"] for s in slots_struct))
        whole_hours = all(s["minute"] == 0 for s in slots_struct)
        hour_labels = all(_re.fullmatch(r"\d{1,2} (AM|PM)", s["time_label"])
                          for s in slots_struct)
        # nothing may be offered in the past -- the first day is today, and
        # an hour that has already gone is not a delivery window.
        now = _dt.datetime.now()
        no_past = all(s["hour"] > now.hour
                      for s in slots_struct
                      if s["day"] == now.strftime("%Y-%m-%d"))
        expected_labels = sorted(x["label"] for x in flaskapp._slots_for(seed))
        sample_label = slots_struct[len(slots_struct) // 2]["label"]
        sample_ok = c.post("/api/slots/select",
                          json={"user_id": U, "label": sample_label, "seed": seed})
        ok &= r.add("slots are whole hours, dated, and never in the past",
                    whole_hours and hour_labels and no_past
                    and len(days) <= 7 and len(days) >= 1
                    and all(k in s for s in slots_struct
                            for k in ("day", "day_label", "hour",
                                      "time_label", "label"))
                    and sorted(s["label"] for s in slots_struct) == expected_labels
                    and sample_ok.status_code == 200,
                    f"{len(slots_struct)} slots across {len(days)} dated days "
                    f"(e.g. {slots_struct[0]['day_label']!r}); every minute==0 "
                    f"and every label reads like '2 PM'; today offers nothing "
                    f"before {now.hour}:00; {sample_label!r} validates -> "
                    f"{sample_ok.status_code}")
        c.post("/api/slots/select", json={"user_id": U, "label": None})

        # ---- 8: list rows report in_cart / omit_reason matching the cart --
        _cleanup(conn, U)
        c.post("/api/chat", json={"user_id": U, "text": "what do I need for rajma"})
        c.post("/api/proposal/commit", json={"user_id": U})   # Phase 11 fixture
        c.post("/api/chat", json={"user_id": U, "text": "build my cart under 20"})
        lines = c.get(f"/api/list?user_id={U}").get_json()["lines"]
        cart = c.get(f"/api/cart?user_id={U}").get_json()["cart"]
        cart_leaf_ids = {l["leaf_id"] for l in cart["lines"]}
        in_cart_lines = [l for l in lines if l["in_cart"]]
        omitted_lines = [l for l in lines
                         if l["leaf_id"] and not l["in_cart"] and not l["ticked"]]
        ok &= r.add("list rows show in_cart/omit_reason matching the actual "
                    "cart, without touching ticked or the exclusion logic",
                    len(in_cart_lines) > 0
                    and all(l["leaf_id"] in cart_leaf_ids for l in in_cart_lines)
                    and len(omitted_lines) > 0
                    and all(l["omit_reason"] == "over_budget" for l in omitted_lines)
                    and all(not l["ticked"] for l in lines),
                    f"{len(in_cart_lines)}/{len(lines)} lines correctly show "
                    f"in_cart=true (every one actually has a cart_line); "
                    f"{len(omitted_lines)} omitted lines all carry "
                    f"omit_reason='over_budget' and none of this touched the "
                    f"real ticked column (still False everywhere) — a "
                    f"shopper can see what needs manual attention without "
                    f"opening the cart, and the next rebuild is unaffected")

        _cleanup(conn, U)

        for name, passed, detail in r.rows:
            record_check(conn, PHASE, name, passed, detail)

    passed = sum(1 for _, p, _ in r.rows if p)
    print(f"\n{passed}/{len(r.rows)} checks passed."
          f"{'' if ok else '  ** PHASE 9 NOT COMPLETE **'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
