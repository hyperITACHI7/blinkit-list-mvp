-- ===========================================================================
-- MVP Phase 4 — surface DDL
--
-- §8 describes rendering and names no tables. Two are required by edge cases.
-- Same `mvp` schema. Idempotent; never drops.
-- ===========================================================================

-- ---------------------------------------------------------------------------
-- unserved_log — edgecaseMVP.md 4.3
--
-- "Log the phrase — the unserved log is a real finding about vocabulary
-- coverage and belongs in the report."
--
-- Every time a user asks for something the system cannot serve, the phrase is
-- recorded. This is the only place the product learns what it is missing, and
-- it costs nothing to collect.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS unserved_log (
    unserved_id SERIAL PRIMARY KEY,
    user_id     TEXT,
    phrase      TEXT NOT NULL,
    outcome     TEXT NOT NULL,      -- unresolved | unserved | ask_budget
    logged_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS unserved_phrase_idx ON unserved_log (lower(phrase));


-- ---------------------------------------------------------------------------
-- list_line — the user's list. The artifact everything else attaches to (§8.1).
--
-- `source` records how a line arrived, so the gap suggestion stays visibly
-- opt-in: a suggested line is inserted ONLY when the user ticks it, and the
-- row records that it began as a suggestion.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS list_line (
    line_id    SERIAL PRIMARY KEY,
    user_id    TEXT NOT NULL,
    leaf_id    INT REFERENCES leaf(leaf_id) ON DELETE CASCADE,
    raw_text   TEXT NOT NULL,          -- exactly what the user typed
    source     TEXT NOT NULL,          -- typed | occasion | suggestion | starter
    ticked     BOOLEAN NOT NULL DEFAULT FALSE,
    quantity   INT NOT NULL DEFAULT 1, -- how many units the shopper wants
    remind_at  TIMESTAMPTZ,            -- "Remind me" — the free rung
    added_at   TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT list_source_known
        CHECK (source IN ('typed', 'occasion', 'suggestion', 'starter',
                          'widget', 'chat')),
    CONSTRAINT list_quantity_positive CHECK (quantity > 0)
);

CREATE INDEX IF NOT EXISTS list_user_idx ON list_line (user_id, added_at);

-- `quantity` was added after this table was already live — CREATE TABLE IF
-- NOT EXISTS is a no-op against an existing table, so the column and its
-- CHECK are also applied explicitly here, same idempotent-migration shape
-- list_source_known already uses below.
ALTER TABLE list_line ADD COLUMN IF NOT EXISTS quantity INT NOT NULL DEFAULT 1;
ALTER TABLE list_line DROP CONSTRAINT IF EXISTS list_quantity_positive;
ALTER TABLE list_line ADD  CONSTRAINT list_quantity_positive CHECK (quantity > 0);

-- CREATE TABLE IF NOT EXISTS silently skips CHECK changes on an existing
-- table, so the constraint is replaced explicitly. Same migration shape as
-- Phase 2 used when S5_authored was added.
--
-- 'widget' is a separate source from 'typed' on purpose. The claim §8.2 makes
-- is that capture happens BEFORE an app is chosen; keeping the two apart is
-- what makes "lines added without ever opening the app" a countable number
-- rather than an assertion. 'chat' (Phase 6) is separate for the same reason.
--
-- THIS FILE IS THE SOLE OWNER of list_source_known. Phase 6 briefly redefined
-- it too, and because preflight runs this file first, the narrower version was
-- reapplied over rows that already used the wider set — the whole app failed
-- to boot with a CheckViolation. Two files dropping and recreating one
-- constraint is order-dependent by construction; a later phase that needs a
-- new source adds it HERE.
ALTER TABLE list_line DROP CONSTRAINT IF EXISTS list_source_known;
ALTER TABLE list_line ADD  CONSTRAINT list_source_known
    CHECK (source IN ('typed', 'occasion', 'suggestion', 'starter',
                      'widget', 'chat'));
