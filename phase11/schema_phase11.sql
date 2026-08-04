-- ===========================================================================
-- MVP Phase 11 — propose items, commit only what's ticked
--
-- Until now the occasion branch resolved a dish and wrote every item to
-- list_line in the same turn, announcing it afterwards: "I've put them on
-- your list." The shopper's only correction was deleting rows. The live
-- RAG fallback did the same. Both now PROPOSE.
--
-- Why this is not occasion_draft (phase8): that table carries a multi-turn
-- WIZARD, and draft.py:_handle_awaiting_selection() intercepts every
-- following turn -- anything it doesn't recognise as add/remove/clear is
-- answered by re-rendering the draft. Correct for a wizard; wrong here,
-- where "build my cart" typed straight after a rajma list must still build
-- the cart. A proposal is INERT: it holds candidates and has no opinion
-- about the conversation.
--
-- Same `mvp` schema. Idempotent; never drops.
-- ===========================================================================

-- One pending proposal per user, singleton like cart_state / occasion_draft.
-- No row = nothing is awaiting a decision.
CREATE TABLE IF NOT EXISTS list_proposal (
    user_id    TEXT PRIMARY KEY,
    kind       TEXT NOT NULL,
    title      TEXT,
    items      JSONB NOT NULL DEFAULT '[]',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT proposal_kind_known
        CHECK (kind IN ('occasion', 'live_fallback', 'category'))
);
