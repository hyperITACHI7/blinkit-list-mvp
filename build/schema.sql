-- ===========================================================================
-- MVP Phase 0 — core DDL
--
-- Base tables from phased_architectureMVP.md §4, with every correction from
-- edgecaseMVP.md §7 applied. Where this file differs from the architecture
-- document, the edge-case document supersedes it and the reason is cited
-- inline.
--
-- Idempotent: safe to re-run. Never drops.
-- ===========================================================================

-- ---------------------------------------------------------------------------
-- leaf — the Level-3 taxonomy. One row per leaf category.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS leaf (
    leaf_id            SERIAL PRIMARY KEY,
    l1                 TEXT      NOT NULL,              -- Snacks & munchies
    l2                 TEXT      NOT NULL,              -- Namkeen & savoury
    leaf_name          TEXT      NOT NULL,              -- Aloo bhujia
    synonyms           TEXT[]    NOT NULL DEFAULT '{}', -- {bhujia, sev, aloo sev}

    -- Ranking inputs (§7.4). consideration_cost is used as a DIVISOR, so a
    -- NULL or 0 would produce a division error or an infinite score that
    -- silently promotes one leaf above all others (edgecase 1.3).
    consideration_cost SMALLINT  NOT NULL DEFAULT 1,

    -- Deny-list membership. Evaluated in a WHERE clause before any inference,
    -- never as a prompt instruction (§7.2).
    sensitive          BOOLEAN   NOT NULL DEFAULT FALSE,

    -- Appears in >40% of occasions (salt, oil, water). Excluded from gap
    -- SUGGESTIONS while still allowed in lists — otherwise every recipe
    -- suggests salt and the product becomes a "no bread in cart" machine
    -- (edgecase 2.3).
    ubiquitous         BOOLEAN   NOT NULL DEFAULT FALSE,

    -- A leaf with zero products cannot be rendered, so it must never be
    -- named as a gap. Set false by the catalogue loader (edgecase 1.8).
    servable           BOOLEAN   NOT NULL DEFAULT TRUE,

    -- Open Food Facts carries no reliable Indian retail price, so the budget
    -- feature runs on synthetic prices derived from a per-leaf band. Stated
    -- rather than hidden (edgecase C3).
    typical_price_band_paise INT4RANGE,

    -- Any change to the taxonomy's meaning invalidates derived embeddings and
    -- occasion mappings. Stamping the version makes that detectable instead
    -- of silent (edgecase 6.4).
    taxonomy_version   TEXT      NOT NULL,

    source             TEXT      NOT NULL,              -- off | category_page | llm_gapfill | manual
    source_url         TEXT,
    captured_at        TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- Leaf identity is a PATH, not a name. "Dark chocolate" can legitimately
    -- exist under both Snacks>Chocolate and Gifting>Confectionery; a bare
    -- UNIQUE(leaf_name) silently drops the second (edgecase 1.1).
    CONSTRAINT leaf_path_uniq  UNIQUE (l1, l2, leaf_name),
    CONSTRAINT leaf_cost_range CHECK (consideration_cost BETWEEN 1 AND 5),
    CONSTRAINT leaf_source_known
        CHECK (source IN ('off', 'category_page', 'llm_gapfill', 'manual'))
);

CREATE INDEX IF NOT EXISTS leaf_l1_l2_idx      ON leaf (l1, l2);
CREATE INDEX IF NOT EXISTS leaf_sensitive_idx  ON leaf (sensitive) WHERE sensitive;
CREATE INDEX IF NOT EXISTS leaf_servable_idx   ON leaf (servable)  WHERE servable;
CREATE INDEX IF NOT EXISTS leaf_synonyms_gin   ON leaf USING gin (synonyms);


-- ---------------------------------------------------------------------------
-- product — concrete purchasable items inside a leaf.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS product (
    product_id       SERIAL PRIMARY KEY,

    -- An orphan product is invisible to resolution, gap detection and every
    -- metric — it exists but can never be found (edgecase 1.2).
    leaf_id          INT  NOT NULL REFERENCES leaf(leaf_id) ON DELETE CASCADE,

    name             TEXT NOT NULL,
    brand            TEXT,
    quantity         TEXT,                    -- "200 g"
    price_paise      INT,                     -- integer paise, never float
    image_ref        TEXT,                    -- https://… (real) or svg:<slug> (rendered)

    -- Where the PRODUCT came from.
    provenance       TEXT NOT NULL,           -- REAL_OFF | SYNTHETIC_LLM

    -- Where the PRICE came from — deliberately separate. A real OFF product
    -- with an invented price must not render a REAL badge over a fabricated
    -- number (edgecase C3 / 4.1).
    price_provenance TEXT NOT NULL DEFAULT 'SYNTHETIC',

    source_url       TEXT,
    captured_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT product_provenance_known
        CHECK (provenance IN ('REAL_OFF', 'SYNTHETIC_LLM')),
    CONSTRAINT product_price_provenance_known
        CHECK (price_provenance IN ('REAL', 'SYNTHETIC')),
    CONSTRAINT product_price_nonneg
        CHECK (price_paise IS NULL OR price_paise >= 0),

    -- Natural key so loaders can ON CONFLICT DO UPDATE. Pipelines get re-run
    -- constantly during development; without this, duplicates corrupt every
    -- count (edgecase 1.5).
    CONSTRAINT product_natural_key UNIQUE (leaf_id, name, quantity)
);

CREATE INDEX IF NOT EXISTS product_leaf_idx       ON product (leaf_id);
CREATE INDEX IF NOT EXISTS product_provenance_idx ON product (provenance);


-- ---------------------------------------------------------------------------
-- leaf_embedding — one vector per leaf. Drives resolution (§7.1) and the
-- threshold-gated fuzzy fallback in the taxonomy join (edgecase C1).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS leaf_embedding (
    leaf_id          INT PRIMARY KEY REFERENCES leaf(leaf_id) ON DELETE CASCADE,
    vec              VECTOR(384) NOT NULL,
    model            TEXT NOT NULL,
    -- Embeddings are only valid for the taxonomy version that produced them.
    taxonomy_version TEXT NOT NULL,
    embedded_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);


-- ---------------------------------------------------------------------------
-- phase_check — records each verification run so a regression is visible
-- rather than discovered later. Not in the architecture doc; added because
-- the parent project's hardest-won lesson was that silent failures cost more
-- than the checks that would have caught them.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS phase_check (
    check_id   SERIAL PRIMARY KEY,
    phase      TEXT NOT NULL,
    check_name TEXT NOT NULL,
    passed     BOOLEAN NOT NULL,
    detail     TEXT,
    ran_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS phase_check_recent_idx ON phase_check (phase, ran_at DESC);
