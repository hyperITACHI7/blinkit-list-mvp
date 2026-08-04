-- Phase 7 — live LLM fallback, sales-pivot persona, merch catalog.
--
-- Two audit-only tables. Neither is read by the resolver, the gate, or the
-- suggestion engine — they exist so a human can later mine what the model
-- proposed, not so the app can trust it automatically. See D14 and
-- phase7/live_suggest.py / phase7/pivot.py for why.

SET search_path TO mvp, public;

-- Every live-fallback attempt, whatever the outcome. `raw_candidates` is what
-- the model said, untrusted; `resolved_leaf_ids` is what survived the SAME
-- taxonomy-join resolver every other input goes through. This table is never
-- read by live_suggest.py itself — writing to it and reading occasion_leaf
-- from it are two different operations, and only a human review step (not
-- yet built) is allowed to promote a phrase from here into
-- phase2/data/event_lists.csv.
CREATE TABLE IF NOT EXISTS live_fallback_log (
    log_id            SERIAL PRIMARY KEY,
    phrase            TEXT NOT NULL,
    raw_candidates    TEXT[],
    resolved_leaf_ids INT[],
    n_proposed        INT NOT NULL,
    n_resolved        INT NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Every off-topic pivot shown, and which product it named. `reason_code`
-- records which path in pivot.pick_pivot() fired, `copy_source` records
-- whether the line survived Groq's phrasing or fell back to a template.
CREATE TABLE IF NOT EXISTS pivot_log (
    pivot_id     SERIAL PRIMARY KEY,
    user_id      TEXT NOT NULL,
    leaf_id      INT NOT NULL REFERENCES leaf(leaf_id) ON DELETE CASCADE,
    l1           TEXT NOT NULL,
    reason_code  TEXT NOT NULL,
    copy_source  TEXT NOT NULL,
    shown_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT pivot_source_known CHECK (copy_source IN ('groq', 'template'))
);
CREATE INDEX IF NOT EXISTS pivot_user_idx ON pivot_log (user_id, shown_at);

-- 'topic_match' added 2026-07-30 -- pick_pivot() now checks whether the
-- message itself names something real (via the taxonomy) before falling
-- back to gap-scoring/rotation. ALTER, not a fresh CREATE CONSTRAINT,
-- because CREATE TABLE IF NOT EXISTS above is a no-op once the table
-- already exists — the old, narrower CHECK would otherwise survive forever.
ALTER TABLE pivot_log DROP CONSTRAINT IF EXISTS pivot_reason_known;
ALTER TABLE pivot_log ADD  CONSTRAINT pivot_reason_known
    CHECK (reason_code IN ('catalog_gap', 'seeded_evergreen', 'topic_match'));
