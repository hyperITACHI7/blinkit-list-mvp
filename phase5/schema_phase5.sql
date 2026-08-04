-- Phase 5 — instrumentation storage.
--
-- Metrics are WRITTEN DOWN, not printed and lost. Every run is stamped with the
-- taxonomy version and a sample fingerprint so a later number can be compared
-- against an earlier one without guessing whether the inputs changed.

SET search_path TO mvp, public;

-- One row per labelled test string per run. Kept at row level (not just
-- aggregates) because the interesting output of this phase is WHICH strings
-- fail, not the headline percentage.
CREATE TABLE IF NOT EXISTS resolution_eval (
    run_id          text        NOT NULL,
    input_text      text        NOT NULL,
    sample          text        NOT NULL,   -- real | synthetic
    input_class     text        NOT NULL,   -- clean|noisy|branded|generic|hinglish|noise
    gold_kind       text        NOT NULL,   -- in_taxonomy|out_of_taxonomy|not_a_product
    gold_leaf_id    integer,
    got_leaf_id     integer,
    got_match_kind  text        NOT NULL,
    got_confidence  real        NOT NULL,
    correct         boolean     NOT NULL,
    error_kind      text        NOT NULL,   -- ok|wrong_leaf|missed|false_positive
    PRIMARY KEY (run_id, input_text, sample),
    CONSTRAINT resolution_eval_sample_ck
        CHECK (sample IN ('real', 'synthetic')),
    CONSTRAINT resolution_eval_gold_kind_ck
        CHECK (gold_kind IN ('in_taxonomy', 'out_of_taxonomy', 'not_a_product')),
    CONSTRAINT resolution_eval_error_kind_ck
        CHECK (error_kind IN ('ok', 'wrong_leaf', 'missed', 'false_positive'))
);

-- Headline numbers, one row per metric per run.
--
-- `claim_strength` is the load-bearing column. edgecaseMVP.md 5.3/5.4 require
-- that a measured number and a wired-but-synthetic number never appear in the
-- same table without a visible distinction — otherwise the report reads as if
-- all six metrics carry equal weight, which is the single most misleading thing
-- this phase could produce.
CREATE TABLE IF NOT EXISTS metric_run (
    run_id          text        NOT NULL,
    metric          text        NOT NULL,
    value           double precision,
    unit            text        NOT NULL,
    claim_strength  text        NOT NULL,
    n              integer,
    detail          text        NOT NULL,
    taxonomy_version text       NOT NULL,
    measured_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, metric),
    CONSTRAINT metric_run_claim_ck CHECK (claim_strength IN (
        'measured',        -- real inputs, real mechanism, hand-labelled truth
        'measured_synth',  -- real mechanism, synthetic INPUTS, stated as such
        'upper_bound',     -- true ceiling, actual value is lower (5.3)
        'mechanism_only',  -- mechanism real, POPULATION synthetic (5.4)
        'not_measurable'   -- out of scope without production access
    ))
);

CREATE INDEX IF NOT EXISTS resolution_eval_run_idx ON resolution_eval (run_id);
CREATE INDEX IF NOT EXISTS resolution_eval_err_idx ON resolution_eval (error_kind);

-- Occasion-resolution eval — same discipline as resolution_eval above.
-- Gold phrases are selected independently of the occasion table (D11).
CREATE TABLE IF NOT EXISTS occasion_eval (
    run_id              text        NOT NULL,
    input_text          text        NOT NULL,
    input_class         text        NOT NULL,   -- alias|exact|servable_dish|unservable|no_occasion
    gold_kind           text        NOT NULL,   -- in_taxonomy|out_of_taxonomy
    gold_occasion_phrase text,
    got_occasion_phrase text,
    got_match_kind      text        NOT NULL,
    got_confidence      real        NOT NULL,
    correct             boolean     NOT NULL,
    error_kind          text        NOT NULL,   -- ok|wrong_occasion|missed|false_positive
    PRIMARY KEY (run_id, input_text),
    CONSTRAINT occasion_eval_gold_kind_ck
        CHECK (gold_kind IN ('in_taxonomy', 'out_of_taxonomy')),
    CONSTRAINT occasion_eval_error_kind_ck
        CHECK (error_kind IN ('ok', 'wrong_occasion', 'missed', 'false_positive'))
);

CREATE INDEX IF NOT EXISTS occasion_eval_run_idx ON occasion_eval (run_id);

-- §9 calls the 60-day repeat rate "wired, value synthetic". It was neither:
-- persona_history carried no timestamp, so the query could not be EXPRESSED,
-- let alone return a synthetic number. A metric whose query cannot execute is
-- not wired, so the column is added here.
--
-- The values are deliberately synthetic and spread across a 90-day window so
-- the 60-day boundary is actually exercised (some purchases fall inside it,
-- some outside). They are derived deterministically from the primary key —
-- reproducible, and obviously not observed behaviour.
ALTER TABLE persona_history
    ADD COLUMN IF NOT EXISTS bought_at timestamptz;

UPDATE persona_history
   SET bought_at = now() - make_interval(days =>
                            (abs(hashtext(user_id) # leaf_id) % 90))
 WHERE bought_at IS NULL;
