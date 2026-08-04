-- Phase 6 — the chat layer and the cart builder.
--
-- Three additions: product ratings (which did not exist), a chat transcript,
-- and a cart that records WHY each product was chosen.

SET search_path TO mvp, public;

-- ---------------------------------------------------------------------------
-- RATINGS — entirely fabricated, and labelled as such
-- ---------------------------------------------------------------------------
-- "Choose the highest-rated product" needs a rating. The `product` table never
-- had one, and there is no compliant source for real Blinkit ratings: Open
-- Food Facts is a food-facts database with no retail ratings, and scraping the
-- live catalogue is ruled out by Design Goal 2.
--
-- So every rating here is INVENTED. It follows the same discipline the price
-- columns already use (C3 / 4.1): the fabrication gets its own provenance
-- column so a synthetic rating can never be rendered as an observed one.
--
-- Values are derived deterministically from product_id, so they are stable
-- across rebuilds and identical on every machine — a rating that changed per
-- run would make the cart builder's "highest rated" choice unreproducible,
-- which is the one property that makes it demonstrable at all.
ALTER TABLE product ADD COLUMN IF NOT EXISTS rating NUMERIC(2,1);
ALTER TABLE product ADD COLUMN IF NOT EXISTS rating_count INT;
ALTER TABLE product ADD COLUMN IF NOT EXISTS rating_provenance TEXT
    NOT NULL DEFAULT 'SYNTHETIC';

ALTER TABLE product DROP CONSTRAINT IF EXISTS product_rating_provenance_known;
ALTER TABLE product ADD  CONSTRAINT product_rating_provenance_known
    CHECK (rating_provenance IN ('REAL', 'SYNTHETIC'));

ALTER TABLE product DROP CONSTRAINT IF EXISTS product_rating_range;
ALTER TABLE product ADD  CONSTRAINT product_rating_range
    CHECK (rating IS NULL OR (rating >= 1.0 AND rating <= 5.0));

-- Deterministic backfill: 3.2 - 4.9, spread so ties are uncommon but possible
-- (the tie-break path must be exercised, not merely written).
UPDATE product
   SET rating = 3.2 + ((abs(hashtext('r' || product_id)) % 18) * 0.1),
       rating_count = 40 + (abs(hashtext('n' || product_id)) % 900)
 WHERE rating IS NULL;

-- ---------------------------------------------------------------------------
-- CHAT
-- ---------------------------------------------------------------------------
-- Lines added by the chatbot use source='chat', for the same reason 'widget'
-- exists: how an item arrived is the interesting part, and collapsing it into
-- 'typed' would make the chat path invisible to every later query.
--
-- The CHECK itself lives in schema_phase4.sql, which owns list_line. This file
-- deliberately does NOT redefine it. It did at first, and since preflight
-- applies phase 4 before phase 6, phase 4's narrower version was reapplied
-- over rows that already used 'chat' and the app failed to boot. One
-- constraint, one owner.

-- The transcript is stored, not just rendered. Without it there is no way to
-- ask later which intents the classifier got wrong — the same reason
-- unserved_log exists (4.3).
CREATE TABLE IF NOT EXISTS chat_turn (
    turn_id     SERIAL PRIMARY KEY,
    user_id     TEXT NOT NULL,
    role        TEXT NOT NULL,          -- user | assistant
    text        TEXT NOT NULL,
    intent      TEXT,                   -- classifier's verdict, on user turns
    intent_src  TEXT,                   -- groq | deterministic | fallback
    payload     JSONB,                  -- what the deterministic layer did
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chat_role_known CHECK (role IN ('user', 'assistant'))
);
CREATE INDEX IF NOT EXISTS chat_user_idx ON chat_turn (user_id, turn_id);

-- ---------------------------------------------------------------------------
-- CART
-- ---------------------------------------------------------------------------
-- One row per chosen product. `reason` records why THAT product and not
-- another, so "picked the highest rated" is auditable rather than asserted,
-- and downgrades caused by the budget are visible instead of silent.
CREATE TABLE IF NOT EXISTS cart_line (
    cart_line_id SERIAL PRIMARY KEY,
    user_id      TEXT NOT NULL,
    leaf_id      INT  NOT NULL REFERENCES leaf(leaf_id) ON DELETE CASCADE,
    product_id   INT  NOT NULL REFERENCES product(product_id) ON DELETE CASCADE,
    price_paise  INT  NOT NULL,
    qty          INT  NOT NULL DEFAULT 1,
    rating       NUMERIC(2,1),
    reason       TEXT NOT NULL,
    built_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT cart_reason_known
        CHECK (reason IN ('top_rated', 'downgraded_for_budget', 'user_picked')),
    CONSTRAINT cart_qty_positive CHECK (qty >= 1),
    CONSTRAINT cart_one_product_per_leaf UNIQUE (user_id, leaf_id)
);

-- 'user_picked' is why these two migrations exist. A line the shopper chose by
-- hand must SURVIVE a rebuild — the auto-builder deletes and re-creates the
-- cart from the list, and since picking an item also removes it from the list,
-- a naive rebuild would silently destroy exactly the choices the shopper made
-- deliberately. `qty` exists for the same reason: the builder always picks one
-- of something, a person does not.
ALTER TABLE cart_line ADD COLUMN IF NOT EXISTS qty INT NOT NULL DEFAULT 1;
ALTER TABLE cart_line DROP CONSTRAINT IF EXISTS cart_reason_known;
ALTER TABLE cart_line ADD  CONSTRAINT cart_reason_known
    CHECK (reason IN ('top_rated', 'downgraded_for_budget', 'user_picked'));
ALTER TABLE cart_line DROP CONSTRAINT IF EXISTS cart_qty_positive;
ALTER TABLE cart_line ADD  CONSTRAINT cart_qty_positive CHECK (qty >= 1);

-- ---------------------------------------------------------------------------
-- MRP — the struck-through "before" price
-- ---------------------------------------------------------------------------
-- The storefront shows "₹34 ₹50 · 32% OFF on MRP". That needs a list price,
-- which the catalogue never had.
--
-- It is invented, exactly like `price_paise` and `rating` before it, and it
-- inherits `price_provenance` rather than getting a fourth column: a made-up
-- discount off a made-up price is one fabrication, not two, and the existing
-- ILLUSTRATIVE PRICE badge already covers the pair.
--
-- Deterministic from product_id so a percentage never changes between runs —
-- a discount that moved on reload would be the most obviously fake thing on
-- the screen. Roughly a third of products get no discount at all, because a
-- catalogue where everything is reduced reads as a fiction.
ALTER TABLE product ADD COLUMN IF NOT EXISTS mrp_paise INT;

UPDATE product
   SET mrp_paise = CASE
       WHEN (abs(hashtext('m' || product_id)) % 3) = 0 THEN NULL
       ELSE round(price_paise * (1.0 +
            ((abs(hashtext('d' || product_id)) % 30) + 5) / 100.0))
   END
 WHERE mrp_paise IS NULL AND price_paise IS NOT NULL;

ALTER TABLE product DROP CONSTRAINT IF EXISTS product_mrp_above_price;
ALTER TABLE product ADD  CONSTRAINT product_mrp_above_price
    CHECK (mrp_paise IS NULL OR price_paise IS NULL OR mrp_paise >= price_paise);

-- A reminder for the WHOLE list, not a line of it.
--
-- `list_line.remind_at` (Phase 4) is per item and stays for the widget's
-- "Remind" rung, but the list surface no longer offers it: reminding someone
-- about one of fourteen items is noise, and the useful unit is the shop.
CREATE TABLE IF NOT EXISTS list_reminder (
    user_id    TEXT PRIMARY KEY,
    remind_at  TIMESTAMPTZ NOT NULL,
    label      TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS cart_user_idx ON cart_line (user_id);

-- The budget the cart was last built with.
--
-- Without this the cart goes stale the moment the list changes: removing an
-- item left it sitting in the cart, so the assistant said "Removed Paneer"
-- while Paneer was still on screen at its price. Remembering the budget is
-- what lets any list change rebuild the cart on the same terms instead of
-- silently disagreeing with the list beside it.
CREATE TABLE IF NOT EXISTS cart_state (
    user_id      TEXT PRIMARY KEY,
    budget_paise INT,
    built_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Items the builder could NOT fit. Dropping an item silently is the one
-- outcome a shopper cannot recover from, so it is recorded and shown.
CREATE TABLE IF NOT EXISTS cart_omission (
    user_id   TEXT NOT NULL,
    leaf_id   INT  NOT NULL REFERENCES leaf(leaf_id) ON DELETE CASCADE,
    reason    TEXT NOT NULL,            -- over_budget | no_products
    built_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, leaf_id)
);
