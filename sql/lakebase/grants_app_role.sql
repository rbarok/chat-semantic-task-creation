-- Grants: app runtime role (T5, T27)
-- Persona: Lakebase | Classification: confidential tables — DML only
-- Role: llm_task_chat_app (NOLOGIN) — grant to Databricks App SP on deploy (T21)
-- Must not: ALL PRIVILEGES; DDL grants to app role (AML.TA0012)
-- Human-in-the-loop: no DB triggers; task INSERT only via Backend confirmation gate

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'llm_task_chat_app') THEN
        CREATE ROLE llm_task_chat_app NOLOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA app TO llm_task_chat_app;

-- chat_sessions (internal): session lifecycle
-- DELETE cascades to messages, proposals, pulse rows, etc. (FK ON DELETE CASCADE).
-- Leadership session cleanup uses DELETE /api/temperature/sessions/{session_ref} only.
GRANT SELECT, INSERT, UPDATE, DELETE ON app.chat_sessions TO llm_task_chat_app;

-- messages (internal): append + read history
GRANT SELECT, INSERT, DELETE ON app.messages TO llm_task_chat_app;

-- task_proposals (confidential): store proposals; update status on accept/reject
GRANT SELECT, INSERT, UPDATE, DELETE ON app.task_proposals TO llm_task_chat_app;

-- tasks (confidential): confirmed persist + status updates
GRANT SELECT, INSERT, UPDATE, DELETE ON app.tasks TO llm_task_chat_app;

-- conversation_analysis (confidential): judge-flagged turns for leadership visibility (T26)
GRANT SELECT, INSERT, DELETE ON app.conversation_analysis TO llm_task_chat_app;

-- turn_eval_queue (internal): async orchestration — sync enqueue; worker/sidecar poll+update (T41)
GRANT SELECT, INSERT, UPDATE, DELETE ON app.turn_eval_queue TO llm_task_chat_app;

-- turn_routing (confidential): unified capture/judge/user routing per turn (T42)
GRANT SELECT, INSERT, UPDATE, DELETE ON app.turn_routing TO llm_task_chat_app;

-- turn_eval_events (confidential): Direct-lane confirm/reject audit for MLflow sidecar (T47)
GRANT SELECT, INSERT, UPDATE, DELETE ON app.turn_eval_events TO llm_task_chat_app;

-- pulse temperature layer (internal): integrator writes; leadership API reads (Phase 5 — T71)
GRANT SELECT, INSERT, UPDATE, DELETE ON app.pulse_timeseries TO llm_task_chat_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON app.pulse_events TO llm_task_chat_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON app.semantic_currents TO llm_task_chat_app;
GRANT SELECT, INSERT, DELETE ON app.pulse_observations TO llm_task_chat_app;

-- Explicit least privilege: no schema DDL
REVOKE CREATE ON SCHEMA app FROM llm_task_chat_app;
