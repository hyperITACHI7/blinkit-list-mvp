-- ===========================================================================
-- MVP Phase 3 — engine DDL
--
-- §7 of phased_architectureMVP.md specifies the engine as a pure function and
-- names no tables at all. Three are nonetheless required, each because an
-- edge case showed the spec could not be implemented as written.
--
-- Same `mvp` schema as Phase 0/1/2. Idempotent; never drops.
-- ===========================================================================

-- ---------------------------------------------------------------------------
-- suggestion_log — REQUIRED BY edgecaseMVP.md 3.3
--
-- §7.4's breadth quota ("at most k of every m suggestions may share a parent
-- the user already buys from") is a STATEFUL rule, but the engine is specified
-- as a stateless pure function. Without per-user suggestion history the quota
-- cannot be implemented at all — as specified it was unimplementable.
--
-- This table doubles as the source for §9's adjacency distribution: one write,
-- two uses.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS suggestion_log (
    suggestion_id SERIAL PRIMARY KEY,
    user_id       TEXT NOT NULL,
    leaf_id       INT  NOT NULL REFERENCES leaf(leaf_id) ON DELETE CASCADE,
    parent_l1     TEXT NOT NULL,
    parent_l2     TEXT NOT NULL,
    occasion_id   INT REFERENCES occasion(occasion_id) ON DELETE SET NULL,

    -- §9 adjacency: is this leaf inside a parent the user already buys from?
    -- Recorded at emit time because it cannot be reconstructed later once the
    -- user's history changes.
    same_l1       BOOLEAN NOT NULL,
    same_l2       BOOLEAN NOT NULL,

    score         REAL,
    reason_code   TEXT,
    shown_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    accepted      BOOLEAN         -- NULL = not yet acted on
);

CREATE INDEX IF NOT EXISTS suggestion_user_idx ON suggestion_log (user_id, shown_at DESC);
CREATE INDEX IF NOT EXISTS suggestion_leaf_idx ON suggestion_log (leaf_id);


-- ---------------------------------------------------------------------------
-- nudge_copy — the §7.5 copy cache, keyed per edgecaseMVP.md 3.5
--
-- The spec keyed it (leaf_id, reason_code). But a leaf can be renamed or
-- re-parented after copy was generated, and the validator that required a
-- verbatim leaf-name match ALREADY PASSED — so stale copy would sail through
-- undetected. Adding leaf_name_hash to the key means a rename orphans its
-- cached copy, which regenerates on the next offline pass.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS nudge_copy (
    leaf_id        INT  NOT NULL REFERENCES leaf(leaf_id) ON DELETE CASCADE,
    reason_code    TEXT NOT NULL,
    leaf_name_hash TEXT NOT NULL,          -- sha256(lower(leaf_name))[:16]
    copy_text      TEXT NOT NULL,
    source         TEXT NOT NULL,          -- groq | template
    generated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),

    PRIMARY KEY (leaf_id, reason_code, leaf_name_hash),
    CONSTRAINT copy_source_known CHECK (source IN ('groq', 'template')),
    -- §7.5: must contain no digits, structurally preventing invented prices.
    CONSTRAINT copy_no_digits CHECK (copy_text !~ '[0-9]')
);


-- ---------------------------------------------------------------------------
-- abstention_log — §7.2
--
-- "returns nothing and logs an abstention. No announcement, no counter shown
-- to the user — silence needs no press release." The silence is user-facing;
-- the engineering still needs the record, or a deny-list that stops working
-- would be invisible.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS abstention_log (
    abstention_id SERIAL PRIMARY KEY,
    user_id       TEXT,
    occasion_id   INT REFERENCES occasion(occasion_id) ON DELETE SET NULL,
    trigger       TEXT NOT NULL,    -- sensitive_leaf_in_cart | sensitive_occasion
    detail        TEXT,
    logged_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);


-- ---------------------------------------------------------------------------
-- persona / persona_history — synthetic users for the demo.
--
-- edgecaseMVP.md 6.5: hand-authored personas mean the demo is only ever tested
-- against flattering cases. At least one ADVERSARIAL persona must ship as a
-- fixture — empty history, all-sensitive cart, and a persona whose entire
-- history sits in one leaf.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS persona (
    user_id     TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    description TEXT,
    adversarial BOOLEAN NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS persona_history (
    user_id  TEXT NOT NULL REFERENCES persona(user_id) ON DELETE CASCADE,
    leaf_id  INT  NOT NULL REFERENCES leaf(leaf_id)    ON DELETE CASCADE,
    PRIMARY KEY (user_id, leaf_id)
);
