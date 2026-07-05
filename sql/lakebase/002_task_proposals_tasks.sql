-- Migration 002: task proposals and tasks
-- Task: T4 | Persona: Lakebase
-- Classification: confidential (security.mdc — task payloads; confirmed writes only)
-- Lakebase objects: app.task_proposals, app.tasks
-- Human-in-the-loop: NO triggers or functions that auto-promote proposal → task (AML.TA0011)
-- Grants: deferred to sql/lakebase/grants_app_role.sql (T5)

CREATE TABLE IF NOT EXISTS app.task_proposals (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id   UUID NOT NULL
        REFERENCES app.chat_sessions (id) ON DELETE CASCADE,
    message_id   UUID
        REFERENCES app.messages (id) ON DELETE SET NULL,
    title        TEXT NOT NULL,
    description  TEXT,
    payload      JSONB,
    status       TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'accepted', 'rejected')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_task_proposals_session_id_created_at
    ON app.task_proposals (session_id, created_at);

CREATE INDEX IF NOT EXISTS idx_task_proposals_status_pending
    ON app.task_proposals (status)
    WHERE status = 'pending';

CREATE TABLE IF NOT EXISTS app.tasks (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    proposal_id    UUID
        REFERENCES app.task_proposals (id) ON DELETE SET NULL,
    user_id        TEXT NOT NULL,
    title          TEXT NOT NULL,
    description    TEXT,
    status         TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'in_progress', 'done', 'cancelled')),
    confirmed_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_tasks_user_id_updated_at
    ON app.tasks (user_id, updated_at DESC);

-- At most one confirmed task per proposal (Backend gate; not an auto-promote trigger)
CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_proposal_id_unique
    ON app.tasks (proposal_id)
    WHERE proposal_id IS NOT NULL;
