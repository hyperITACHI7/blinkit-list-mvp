-- ===========================================================================
-- MVP Phase 2 — knowledge layer DDL
--
-- Base tables from phased_architectureMVP.md §6.6, with the corrections from
-- edgecaseMVP.md applied. Where this differs from the architecture document,
-- the edge-case document supersedes it and the reason is cited inline.
--
-- Lives in the same `mvp` schema as Phase 0/1. Idempotent; never drops.
-- ===========================================================================

-- ---------------------------------------------------------------------------
-- occasion — a thing a user is trying to do. Dishes, events, situations.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS occasion (
    occasion_id      SERIAL PRIMARY KEY,
    phrase           TEXT NOT NULL,          -- canonical trigger: "birthday party"
    canonical_name   TEXT NOT NULL,          -- display: "Birthday party"
    kind             TEXT NOT NULL,          -- dish | event | situation

    -- §7's assemble() assumes the occasion is already resolved, but nothing
    -- performed that resolution. Users type "bday party", "b'day", "kids
    -- birthday". Aliases + embedding give the same treatment leaves already
    -- have (edgecaseMVP.md 2.4).
    aliases          TEXT[] NOT NULL DEFAULT '{}',

    -- §7.2's deny-list operates on LEAVES IN THE CART. A sensitive occasion
    -- phrase ("period pain", "hangover") never touches a cart leaf, so the
    -- H18 guard had a hole. A sensitive occasion may return a list but emits
    -- NO gap suggestion, silently (edgecaseMVP.md 2.5).
    sensitive        BOOLEAN NOT NULL DEFAULT FALSE,

    -- An occasion whose core-item recall is below bar is NOT served. Better a
    -- missing feature than a confidently wrong list (§6.7).
    servable         BOOLEAN NOT NULL DEFAULT FALSE,

    taxonomy_version TEXT NOT NULL,
    embedding        VECTOR(384),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT occasion_phrase_uniq UNIQUE (phrase),
    CONSTRAINT occasion_kind_known  CHECK (kind IN ('dish', 'event', 'situation'))
);

CREATE INDEX IF NOT EXISTS occasion_kind_idx      ON occasion (kind);
CREATE INDEX IF NOT EXISTS occasion_aliases_gin   ON occasion USING gin (aliases);
CREATE INDEX IF NOT EXISTS occasion_servable_idx  ON occasion (servable) WHERE servable;


-- ---------------------------------------------------------------------------
-- occasion_source_vote — one row per (occasion, leaf, source). The raw
-- evidence the agreement gate reads. Never deleted, so a threshold change can
-- be re-run without re-fetching anything.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS occasion_source_vote (
    occasion_id INT  NOT NULL REFERENCES occasion(occasion_id) ON DELETE CASCADE,
    leaf_id     INT  NOT NULL REFERENCES leaf(leaf_id)         ON DELETE CASCADE,
    source      TEXT NOT NULL,        -- S1_recipe | S2_llm | S3_embed | S4_corpus
    confidence  REAL NOT NULL DEFAULT 0.5,
    raw_text    TEXT,                 -- what the source actually said

    -- HOW the proposal resolved to this leaf. Added because C1 found the
    -- architecture's fuzzy fallback had no distance threshold: it always
    -- returned the nearest leaf, so every hallucination became a legitimate-
    -- looking vote. Recording match_kind also lets the gate refuse to treat a
    -- fuzzy-resolved vote and an S3_embed vote as two independent sources —
    -- they are the same signal (edgecaseMVP.md C1, C2).
    match_kind  TEXT NOT NULL,        -- exact | synonym | trigram | embedding
    voted_at    TIMESTAMPTZ NOT NULL DEFAULT now(),

    PRIMARY KEY (occasion_id, leaf_id, source),
    -- S5_authored: hand-written occasion lists for events, which have no
    -- ground-truth source the way recipes are ground truth for dishes. Same
    -- epistemic standing as S1 — a stated requirement, not an inference — so
    -- it auto-accepts alone for the same reason (see data/event_lists.csv).
    CONSTRAINT vote_source_known
        CHECK (source IN ('S1_recipe', 'S2_llm', 'S3_embed', 'S4_corpus',
                          'S5_authored')),
    CONSTRAINT vote_match_kind_known
        CHECK (match_kind IN ('exact', 'synonym', 'trigram', 'embedding'))
);

CREATE INDEX IF NOT EXISTS vote_occasion_idx ON occasion_source_vote (occasion_id);
CREATE INDEX IF NOT EXISTS vote_kind_idx     ON occasion_source_vote (match_kind);


-- ---------------------------------------------------------------------------
-- occasion_leaf — the gate's decision. What the engine actually reads.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS occasion_leaf (
    occasion_id  INT  NOT NULL REFERENCES occasion(occasion_id) ON DELETE CASCADE,
    leaf_id      INT  NOT NULL REFERENCES leaf(leaf_id)         ON DELETE CASCADE,

    -- 0..1. Separates CORE items (candles for a birthday — completeness is
    -- judged on these) from OPTIONAL ones (streamers — where discovery can
    -- be seated).
    strength     REAL NOT NULL,
    n_sources    SMALLINT NOT NULL,     -- raw vote count
    n_effective  SMALLINT NOT NULL,     -- after C2 correlation collapse
    status       TEXT NOT NULL,         -- auto_accept | human_confirmed | review | rejected
    reason       TEXT,                  -- why the gate decided this
    decided_at   TIMESTAMPTZ NOT NULL DEFAULT now(),

    PRIMARY KEY (occasion_id, leaf_id),
    CONSTRAINT ol_strength_range CHECK (strength >= 0 AND strength <= 1),
    CONSTRAINT ol_status_known
        CHECK (status IN ('auto_accept', 'human_confirmed', 'review', 'rejected'))
);

CREATE INDEX IF NOT EXISTS ol_occasion_idx ON occasion_leaf (occasion_id);
CREATE INDEX IF NOT EXISTS ol_status_idx   ON occasion_leaf (status);


-- ---------------------------------------------------------------------------
-- occasion_core_item — the completeness check (§6.7).
--
-- A hand-listed 3-5 items per occasion that a reasonable person would call
-- obviously required. This is VERIFICATION, not authoring: measuring whether
-- the pipeline found the candles, not building the list by hand.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS occasion_core_item (
    occasion_id INT  NOT NULL REFERENCES occasion(occasion_id) ON DELETE CASCADE,
    leaf_id     INT  NOT NULL REFERENCES leaf(leaf_id)         ON DELETE CASCADE,
    PRIMARY KEY (occasion_id, leaf_id)
);


-- ---------------------------------------------------------------------------
-- gate_run — one row per pipeline run. The architecture says to "log the
-- actual auto-accept proportion from the first run and recalibrate rather
-- than trusting this estimate" (§6.5). This is where that lives.
-- ---------------------------------------------------------------------------
-- ---------------------------------------------------------------------------
-- Migrations. CREATE TABLE IF NOT EXISTS silently skips an existing table, so
-- a changed CHECK constraint must be applied explicitly or it never lands.
-- ---------------------------------------------------------------------------
ALTER TABLE occasion_source_vote DROP CONSTRAINT IF EXISTS vote_source_known;
ALTER TABLE occasion_source_vote ADD  CONSTRAINT vote_source_known
    CHECK (source IN ('S1_recipe', 'S2_llm', 'S3_embed', 'S4_corpus',
                      'S5_authored'));


CREATE TABLE IF NOT EXISTS gate_run (
    run_id        SERIAL PRIMARY KEY,
    occasions     INT NOT NULL,
    votes         INT NOT NULL,
    pairs         INT NOT NULL,
    auto_accepted INT NOT NULL,
    review_queued INT NOT NULL,
    rejected      INT NOT NULL,
    notes         TEXT,
    ran_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
