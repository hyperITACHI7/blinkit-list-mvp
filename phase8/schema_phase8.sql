-- Phase 8 — clarify-then-draft occasion flow.
--
-- Today's occasion branch resolves and auto-inserts every item instantly.
-- This adds a multi-turn path for event/situation occasions specifically:
-- ask budget (and, where it genuinely applies, a quantity) BEFORE
-- generating anything, scale quantities for real, filter the candidate
-- list to the stated budget (never silently -- excluded items are always
-- recorded), and present it as a draft the user picks from before
-- anything lands on their actual list. Dish occasions are untouched --
-- both new occasion columns default FALSE, which is the exact behavior
-- every dish occasion already has today.

SET search_path TO mvp, public;

ALTER TABLE occasion ADD COLUMN IF NOT EXISTS ask_budget BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE occasion ADD COLUMN IF NOT EXISTS ask_quantity BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE occasion ADD COLUMN IF NOT EXISTS quantity_unit_label TEXT;

-- How many quantity-units ONE retail item covers -- e.g. "one 2L cola
-- covers 4 guests" -> coverage=4. Authored, same S5_authored epistemic
-- status as event_lists.csv itself (a stated estimate a shopper would
-- actually use, not measured) -- only populated for occasions that
-- ask_quantity. A missing row for a given (occasion, leaf) is a safe,
-- deliberate fallback in build_draft(), not an error: coverage defaults
-- to 1 (one item per quantity-unit) rather than crashing on absent data.
CREATE TABLE IF NOT EXISTS occasion_leaf_qty (
    occasion_id INT NOT NULL REFERENCES occasion(occasion_id) ON DELETE CASCADE,
    leaf_id     INT NOT NULL REFERENCES leaf(leaf_id) ON DELETE CASCADE,
    coverage    NUMERIC NOT NULL CHECK (coverage > 0),
    PRIMARY KEY (occasion_id, leaf_id)
);

-- One active draft per user -- same singleton pattern as cart_state
-- (phase6/schema_phase6.sql). Nothing here is ever read by the resolver,
-- the gate, or the suggestion engine; it exists purely to hold
-- conversation state across turns while a draft is being built, something
-- no other part of this app has needed before Phase 8.
CREATE TABLE IF NOT EXISTS occasion_draft (
    user_id             TEXT PRIMARY KEY,
    occasion_id         INT NOT NULL REFERENCES occasion(occasion_id),
    stage               TEXT NOT NULL,
    budget_paise        INT,
    quantity_n          INT,
    draft_items         JSONB NOT NULL DEFAULT '[]',
    excluded_for_budget JSONB NOT NULL DEFAULT '[]',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT draft_stage_known CHECK (
        stage IN ('awaiting_budget', 'awaiting_quantity', 'awaiting_selection'))
);
