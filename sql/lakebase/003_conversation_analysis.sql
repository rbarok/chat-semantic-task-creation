-- Migration 003: judge-flagged conversation analysis (Phase 2 — T26)
-- Persona: Lakebase
-- Classification: confidential (security.mdc — full request/response text; judge rationale)
-- Lakebase objects: app.conversation_analysis
-- Human-in-the-loop: NO triggers or functions that INSERT app.tasks (AML.TA0011)
-- Grants: deferred to sql/lakebase/grants_app_role.sql (T27)
-- Backend policy: INSERT only when judge is_assignable_task=true (T33+)

CREATE TABLE IF NOT EXISTS app.conversation_analysis (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id            UUID NOT NULL
        REFERENCES app.chat_sessions (id) ON DELETE CASCADE,
    user_message_id       UUID
        REFERENCES app.messages (id) ON DELETE SET NULL,
    assistant_message_id  UUID
        REFERENCES app.messages (id) ON DELETE SET NULL,
    user_content          TEXT NOT NULL,
    assistant_content     TEXT NOT NULL,
    is_assignable_task    BOOLEAN NOT NULL DEFAULT TRUE
        CHECK (is_assignable_task = TRUE),
    confidence            NUMERIC(4, 3) NOT NULL
        CHECK (confidence >= 0 AND confidence <= 1),
    sentiment_polarity    TEXT NOT NULL
        CHECK (sentiment_polarity IN ('positive', 'neutral', 'negative')),
    themes                JSONB NOT NULL DEFAULT '[]'::jsonb,
    rationale             TEXT NOT NULL,
    suggested_title       TEXT,
    mlflow_run_id         TEXT,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_conversation_analysis_session_id_created_at
    ON app.conversation_analysis (session_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_conversation_analysis_created_at
    ON app.conversation_analysis (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_conversation_analysis_mlflow_run_id
    ON app.conversation_analysis (mlflow_run_id)
    WHERE mlflow_run_id IS NOT NULL;
