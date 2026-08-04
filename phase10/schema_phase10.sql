-- ===========================================================================
-- MVP Phase 10 — category browsing
--
-- Until now the only thing the app could resolve was a LEAF. Typing a
-- category name ("kitchen items", "crockery", "car accessories") had no
-- branch to land in: it classified as add_items and failed to resolve, or
-- as chitchat and got a sales pivot. Neither is an answer to "show me what
-- you have in X".
--
-- This table is the alias layer for L1/L2 names, the exact counterpart of
-- leaf.synonyms one level up the tree. It exists for the same reason that
-- one does: "kitchen" is not the literal name of any category, but it is
-- what people type.
--
-- Rows are loaded from phase10/data/category_aliases.csv by
-- load_categories.py. Per vault/06-gotchas.md G13, do NOT patch this table
-- directly -- a live-only fix silently reverts on the next rebuild.
--
-- Same `mvp` schema. Idempotent; never drops.
-- ===========================================================================

CREATE TABLE IF NOT EXISTS category_alias (
    alias      TEXT PRIMARY KEY,
    level      TEXT NOT NULL,
    cat_name   TEXT NOT NULL,
    CONSTRAINT category_level_known CHECK (level IN ('l1', 'l2'))
);

-- Trigram index over the alias text, mirroring how leaf synonyms are
-- searched in build/resolve.py's tier 3. Without this the fuzzy tier does a
-- sequential scan on every unmatched browse.
CREATE INDEX IF NOT EXISTS category_alias_trgm
    ON category_alias USING gin (alias gin_trgm_ops);
