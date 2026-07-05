-- Migration 001: chat sessions and messages
-- Task: T3 | Persona: Lakebase
-- Classification: internal (security.mdc — not confidential; no task payloads)
-- Lakebase objects: app.chat_sessions, app.messages
-- Grants: deferred to sql/lakebase/grants_app_role.sql (T5)

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.chat_sessions (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     TEXT NOT NULL,
    title       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_sessions_user_id_updated_at
    ON app.chat_sessions (user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS app.messages (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id  UUID NOT NULL
        REFERENCES app.chat_sessions (id) ON DELETE CASCADE,
    role        TEXT NOT NULL
        CHECK (role IN ('system', 'user', 'assistant', 'tool')),
    content     TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_messages_session_id_created_at
    ON app.messages (session_id, created_at);
