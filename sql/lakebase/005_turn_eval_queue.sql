-- Migration 005: async turn eval orchestration queue (Phase 3 — T41)
-- Persona: Lakebase
-- Classification: internal orchestration; capture_task_* snapshots may hold confidential task text
-- Lakebase objects: app.turn_eval_queue
-- Human-in-the-loop: NO triggers or functions that INSERT app.tasks (AML.TA0011)
-- Grants: deferred to sql/lakebase/grants_app_role.sql (T43)
-- Status machine: pending_judge → processing_judge → pending_mlflow → processing_mlflow → done | failed

CREATE TABLE IF NOT EXISTS app.turn_eval_queue (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id              UUID NOT NULL
        REFERENCES app.chat_sessions (id) ON DELETE CASCADE,
    user_message_id         UUID NOT NULL
        REFERENCES app.messages (id) ON DELETE CASCADE,
    assistant_message_id    UUID NOT NULL
        REFERENCES app.messages (id) ON DELETE CASCADE,
    turn_index              INTEGER NOT NULL
        CHECK (turn_index >= 0),

    status                  TEXT NOT NULL DEFAULT 'pending_judge'
        CHECK (status IN (
            'pending_judge',
            'processing_judge',
            'pending_mlflow',
            'processing_mlflow',
            'done',
            'failed'
        )),

    -- Capture snapshot from sync lane (POST /api/chat) — not full message bodies
    capture_proposed_task   BOOLEAN NOT NULL DEFAULT FALSE,
    capture_task_title      TEXT,
    capture_task_description TEXT,
    capture_endpoint        TEXT,
    capture_latency_ms      NUMERIC(12, 3),
    capture_prompt_tokens   INTEGER,
    capture_completion_tokens INTEGER,

    -- Set by async judge / MLflow sidecar jobs
    judge_routing           TEXT,
    mlflow_run_id           TEXT,

    retry_count             INTEGER NOT NULL DEFAULT 0
        CHECK (retry_count >= 0),
    error_message           TEXT,

    judge_completed_at      TIMESTAMPTZ,
    mlflow_completed_at     TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_turn_eval_queue_session_user_message
        UNIQUE (session_id, user_message_id)
);

-- Judge worker: poll pending_judge rows in FIFO order
CREATE INDEX IF NOT EXISTS idx_turn_eval_queue_pending_judge
    ON app.turn_eval_queue (created_at ASC)
    WHERE status = 'pending_judge';

-- MLflow sidecar: poll pending_mlflow rows in FIFO order
CREATE INDEX IF NOT EXISTS idx_turn_eval_queue_pending_mlflow
    ON app.turn_eval_queue (judge_completed_at ASC NULLS LAST, created_at ASC)
    WHERE status = 'pending_mlflow';

CREATE INDEX IF NOT EXISTS idx_turn_eval_queue_session_id_created_at
    ON app.turn_eval_queue (session_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_turn_eval_queue_mlflow_run_id
    ON app.turn_eval_queue (mlflow_run_id)
    WHERE mlflow_run_id IS NOT NULL;
