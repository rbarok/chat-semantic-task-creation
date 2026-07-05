-- Migration 007: Direct-lane eval events for MLflow sidecar (Phase 3 — T47)
-- Persona: Lakebase
-- Classification: confidential (links confirmed tasks to eval trace)
-- Lakebase objects: app.turn_eval_events
-- Human-in-the-loop: audit-only; NO INSERT app.tasks (AML.TA0011)
-- Grants: sql/lakebase/grants_app_role.sql

CREATE TABLE IF NOT EXISTS app.turn_eval_events (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type          TEXT NOT NULL
        CHECK (event_type IN ('task_confirmed', 'task_rejected', 'user_action_updated')),
    status              TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'processing', 'done', 'failed')),

    session_id          UUID NOT NULL
        REFERENCES app.chat_sessions (id) ON DELETE CASCADE,
    task_id             UUID
        REFERENCES app.tasks (id) ON DELETE SET NULL,
    proposal_id         UUID
        REFERENCES app.task_proposals (id) ON DELETE SET NULL,
    turn_routing_id     UUID
        REFERENCES app.turn_routing (id) ON DELETE SET NULL,
    user_message_id     UUID
        REFERENCES app.messages (id) ON DELETE SET NULL,

    user_action         TEXT
        CHECK (user_action IS NULL OR user_action IN ('accepted', 'rejected', 'ignored')),
    authoritative_decision TEXT NOT NULL DEFAULT 'user'
        CHECK (authoritative_decision IN ('pending', 'user', 'capture', 'judge')),
    user_overrides_judge BOOLEAN,

    mlflow_run_id       TEXT,
    retry_count         INTEGER NOT NULL DEFAULT 0
        CHECK (retry_count >= 0),
    error_message       TEXT,

    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_turn_eval_events_pending
    ON app.turn_eval_events (created_at ASC)
    WHERE status = 'pending';

CREATE INDEX IF NOT EXISTS idx_turn_eval_events_task_id
    ON app.turn_eval_events (task_id)
    WHERE task_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_turn_eval_events_session_id_created_at
    ON app.turn_eval_events (session_id, created_at DESC);
