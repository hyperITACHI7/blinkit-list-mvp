-- ===========================================================================
-- MVP Phase 12 — the need engine
--
-- Idempotent: safe to re-run. Never drops. Applied by phase4/app.py's
-- preflight() alongside every other phase schema.
--
-- WHY A SEPARATE TABLE AND NOT MORE COLUMNS ON `leaf`
-- ---------------------------------------------------
-- `leaf` holds FACTS: the path, the authored synonyms, the deny-list flags,
-- the price band. Every one of them was either hand-authored or loaded from a
-- source with a URL, and phases 2-11 read them as ground truth.
--
-- Everything below is INFERRED. It is a retrieval aid written by a model, and
-- it is wrong sometimes. Mixing the two in one table would mean every
-- existing query that reads `leaf` silently starts reading model output, and
-- the provenance discipline the rest of this project keeps (D6 — every
-- synthetic field is badged) would be broken by a schema change rather than
-- by a decision.
--
-- So: one row per leaf, in its own table, joined only by the code that wants
-- inferred metadata. Drop this table and the app still works exactly as it
-- did before Phase 12 — the retrieval tiers that read it simply return
-- nothing and the deterministic tiers carry the query. That is the intended
-- failure mode.
-- ===========================================================================

-- ---------------------------------------------------------------------------
-- leaf_enrichment — inferred SEARCH metadata. Never a factual claim.
--
-- The distinction §9 asks for, enforced by what the columns are allowed to
-- hold: there is deliberately no `compatible_with`, no `ingredients`, no
-- `dietary`, no `material`. Those are facts about a product and this table
-- cannot carry them, so no amount of prompt drift can put them here.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS leaf_enrichment (
    leaf_id          INT PRIMARY KEY REFERENCES leaf(leaf_id) ON DELETE CASCADE,

    -- "mosquito repellent", "microfibre cleaning cloth". The category-neutral
    -- name for the thing, which is what a need-engine concept looks like.
    generic_type     TEXT   NOT NULL,

    -- Extra ways to SAY it. Distinct from leaf.synonyms, which are authored
    -- and trusted; these are inferred and scored lower (p12config.TIER_WEIGHTS).
    aliases          TEXT[] NOT NULL DEFAULT '{}',

    -- What NEED it serves: "hydration", "device charging", "dust removal".
    functional_needs TEXT[] NOT NULL DEFAULT '{}',

    -- What PROBLEM it fixes: "phone dies while travelling", "cables tangled".
    problems_solved  TEXT[] NOT NULL DEFAULT '{}',

    -- Where it plausibly gets used: "travel", "desk", "car interior".
    common_contexts  TEXT[] NOT NULL DEFAULT '{}',

    -- Occasions it plausibly belongs to: "house party", "exam week".
    occasion_tags    TEXT[] NOT NULL DEFAULT '{}',

    -- Raw query strings a shopper might type to reach it.
    search_terms     TEXT[] NOT NULL DEFAULT '{}',

    -- Provenance, same discipline as product.provenance (D6). There is no
    -- 'REAL' value here on purpose: nothing in this table is ever a fact.
    --
    --   LLM_INFERRED  a model wrote it
    --   DERIVED       computed deterministically from the leaf's OWN facts
    --                 (its path and authored synonyms) — no inference at all
    --   MANUAL        hand-authored
    --
    -- DERIVED is a distinct value rather than being folded into MANUAL
    -- because the two have opposite trust: MANUAL was checked by a person,
    -- DERIVED was checked by nobody but also claims nothing new.
    source           TEXT   NOT NULL DEFAULT 'LLM_INFERRED',

    -- Hash of the FACTUAL input (l1|l2|leaf_name|synonyms) that produced this
    -- row. Re-running the enricher recomputes it and skips any leaf whose
    -- facts have not moved — that is what makes ingestion idempotent (§34)
    -- without needing a truncate-and-reload.
    source_hash      TEXT   NOT NULL,

    -- Enrichment is only valid for the taxonomy that produced it, exactly as
    -- leaf_embedding.taxonomy_version is (build/schema.sql).
    taxonomy_version TEXT   NOT NULL,
    enriched_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- The flattened retrieval document. Written by the loader rather than
    -- generated, because array_to_string() is not IMMUTABLE and so cannot be
    -- used in a generated column.
    search_doc       TEXT   NOT NULL,

    CONSTRAINT leaf_enrichment_source_known
        CHECK (source IN ('LLM_INFERRED', 'DERIVED', 'MANUAL')),
    CONSTRAINT leaf_enrichment_generic_type_nonempty
        CHECK (length(btrim(generic_type)) > 0)
);

-- The allowed-source list has grown once already (DERIVED was added after the
-- first run), and `CREATE TABLE IF NOT EXISTS` cannot revise a constraint on
-- a table that already exists — it simply skips the whole statement, so the
-- new value is rejected by the old rule with no warning that the schema file
-- and the database disagree. Re-asserting it explicitly is what makes this
-- file idempotent in the sense that matters: re-running it converges the
-- database on what the file says, rather than only on what it said the first
-- time. Dropping and re-adding a CHECK touches no data.
ALTER TABLE leaf_enrichment
    DROP CONSTRAINT IF EXISTS leaf_enrichment_source_known;
ALTER TABLE leaf_enrichment
    ADD CONSTRAINT leaf_enrichment_source_known
    CHECK (source IN ('LLM_INFERRED', 'DERIVED', 'MANUAL'));

-- to_tsvector WITH AN EXPLICIT REGCONFIG is immutable, so this one can be
-- generated. Without the explicit 'english' it depends on a GUC and Postgres
-- rejects it.
ALTER TABLE leaf_enrichment
    ADD COLUMN IF NOT EXISTS search_tsv tsvector
    GENERATED ALWAYS AS (to_tsvector('english', search_doc)) STORED;

CREATE INDEX IF NOT EXISTS leaf_enrichment_tsv_idx
    ON leaf_enrichment USING gin (search_tsv);

-- The lexical half of the hybrid (§12). Trigram catches what stemming can't:
-- typos, and transliterations that share characters but no dictionary root.
CREATE INDEX IF NOT EXISTS leaf_enrichment_doc_trgm_idx
    ON leaf_enrichment USING gin (search_doc gin_trgm_ops);

CREATE INDEX IF NOT EXISTS leaf_enrichment_generic_trgm_idx
    ON leaf_enrichment USING gin (generic_type gin_trgm_ops);


-- ---------------------------------------------------------------------------
-- need_plan_log — §27, the observability requirement.
--
-- One row per need-engine turn, holding EVERY stage: what was asked, what the
-- model understood, what concepts it produced, what retrieval found and what
-- survived ranking. Without this a bad answer is indistinguishable from a bad
-- model, and the project already learned that lesson expensively in Phase 5
-- (a single aggregate accuracy number hid which tier was wrong).
--
-- Written on every need-engine turn, read by nothing at runtime. It is a
-- development instrument, not state.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS need_plan_log (
    plan_id        SERIAL PRIMARY KEY,
    user_id        TEXT NOT NULL,
    query          TEXT NOT NULL,

    -- Stage 1 — what the model made of it.
    intent_type    TEXT,
    plan_source    TEXT NOT NULL,        -- groq | deterministic | none
    context        JSONB,
    commerce_relevance REAL,

    -- Stage 2 — the plan itself, need groups and their concepts.
    need_groups    JSONB,

    -- Stage 3 — retrieval, per concept, with scores and the tier that matched.
    retrieval      JSONB,

    -- Stage 4 — what actually reached the shopper, after diversity and caps.
    final_leaf_ids INT[]  NOT NULL DEFAULT '{}',
    outcome        TEXT   NOT NULL,      -- served | nothing_relevant | no_plan
    ms             INT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS need_plan_log_recent_idx
    ON need_plan_log (created_at DESC);
CREATE INDEX IF NOT EXISTS need_plan_log_user_idx
    ON need_plan_log (user_id, created_at DESC);
