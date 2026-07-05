-- Migration 006: unified per-turn routing record (Phase 3 — T42)
-- Persona: Lakebase
-- Classification: confidential (capture/judge fields; links to messages)
-- Lakebase objects: app.turn_routing
-- Precedence: user (Direct lane) > capture proposal > judge recommendation (AML.TA0011)
-- Human-in-the-loop: NO triggers or functions that INSERT app.tasks
-- Grants: deferred to sql/lakebase/grants_app_role.sql (T43)

CREATE TABLE IF NOT EXISTS app.turn_routing (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id              UUID NOT NULL
        REFERENCES app.chat_sessions (id) ON DELETE CASCADE,
    user_message_id         UUID NOT NULL
        REFERENCES app.messages (id) ON DELETE CASCADE,
    assistant_message_id    UUID NOT NULL
        REFERENCES app.messages (id) ON DELETE CASCADE,
    turn_index              INTEGER NOT NULL
        CHECK (turn_index >= 0),

    -- Capture LLM snapshot (sync lane)
    capture_proposed_task   BOOLEAN NOT NULL DEFAULT FALSE,
    capture_task_title      TEXT,
    capture_task_description TEXT,

    -- Judge LLM output (async lane — recommendation only, never authoritative over user)
    judge_assignable        BOOLEAN,
    judge_confidence        NUMERIC(4, 3)
        CHECK (judge_confidence IS NULL OR (judge_confidence >= 0 AND judge_confidence <= 1)),
    judge_sentiment         TEXT
        CHECK (judge_sentiment IS NULL OR judge_sentiment IN ('positive', 'neutral', 'negative')),
    judge_suggested_title   TEXT,
    judge_themes            JSONB NOT NULL DEFAULT '[]'::jsonb,
    judge_rationale         TEXT,
    judge_endpoint          TEXT,
    judge_latency_ms        NUMERIC(12, 3),

    capture_judge_agreement BOOLEAN,
    judge_routing           TEXT,

    -- Direct lane — user has highest precedence when set
    user_action             TEXT
        CHECK (user_action IS NULL OR user_action IN ('accepted', 'rejected', 'ignored')),
    authoritative_decision  TEXT NOT NULL DEFAULT 'pending'
        CHECK (authoritative_decision IN ('pending', 'user', 'capture', 'judge')),
    user_overrides_judge    BOOLEAN,

    analysis_id             UUID
        REFERENCES app.conversation_analysis (id) ON DELETE SET NULL,

    mlflow_run_id           TEXT,

    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_turn_routing_session_user_message
        UNIQUE (session_id, user_message_id)
);

CREATE INDEX IF NOT EXISTS idx_turn_routing_session_id_created_at
    ON app.turn_routing (session_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_turn_routing_user_action
    ON app.turn_routing (user_action)
    WHERE user_action IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_turn_routing_analysis_id
    ON app.turn_routing (analysis_id)
    WHERE analysis_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_turn_routing_mlflow_run_id
    ON app.turn_routing (mlflow_run_id)
    WHERE mlflow_run_id IS NOT NULL;
