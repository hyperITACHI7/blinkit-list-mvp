-- ===========================================================================
-- MVP Phase 9 — real delivery scheduling and illustrative early payment
--
-- §8.1 scoped "Schedule delivery" as a deliberate wireframe and "Remind me"
-- as a real feature that shipped as a hardcoded stub instead. Live feedback
-- asked for both to actually work, plus a third thing that never existed:
-- paying early to lock in a slot. See vault/05-decisions.md for why the
-- wireframe call was reversed.
--
-- "Early payment" here is illustrative only, same epistemic status as every
-- price/rating in this app — no real payment gateway, no card/UPI-ID input
-- fields anywhere. amount_paise is always computed server-side from the
-- live cart total, never accepted from the client (phase4/app.py).
--
-- Same `mvp` schema. Idempotent; never drops.
-- ===========================================================================

-- One active choice per user, singleton like cart_state / occasion_draft.
-- No row = instant / 10-minute delivery, today's default.
CREATE TABLE IF NOT EXISTS delivery_slot (
    user_id     TEXT PRIMARY KEY,
    label       TEXT NOT NULL,
    selected_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Singleton per user. A payment claim must not outlive the cart it was for
-- (same principle as cart_state/rebuild_if_exists) -- phase4/app.py deletes
-- this row on every list mutation and re-derives amount_paise from the live
-- cart at confirm time.
CREATE TABLE IF NOT EXISTS order_payment (
    user_id      TEXT PRIMARY KEY,
    method       TEXT NOT NULL,
    amount_paise INT NOT NULL,
    paid_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT payment_method_known CHECK (method IN ('upi', 'card', 'cod'))
);
