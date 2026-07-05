-- UC DDL: turn routing summary for leadership analytics (Phase 4 — T67)
-- Persona: Unity Catalog | Environment: dev only
-- UC objects: dev_llm_chat.analytics.turn_routing_summary
-- Source (sync T67): app.turn_routing on Lakebase (dev instance)
-- Classification: internal metadata — no full message bodies (AML.TA0010)
-- Must not: prod catalog; full transcript sync

CREATE TABLE IF NOT EXISTS dev_llm_chat.analytics.turn_routing_summary (
    routing_id              STRING NOT NULL COMMENT 'Lakebase turn_routing UUID',
    session_id              STRING NOT NULL COMMENT 'Chat session UUID',
    turn_index              INT NOT NULL COMMENT 'Zero-based turn index in session',
    judge_sentiment         STRING COMMENT 'positive | neutral | negative',
    judge_assignable        BOOLEAN COMMENT 'Judge recommendation only — not task assignment',
    capture_proposed_task   BOOLEAN NOT NULL COMMENT 'Capture LLM proposed a task card',
    authoritative_decision  STRING NOT NULL COMMENT 'pending | user | capture | judge',
    user_action             STRING COMMENT 'accepted | rejected | ignored',
    assignment_source       STRING NOT NULL COMMENT 'Computed leadership label (Phase 4)',
    user_overrides_judge    BOOLEAN COMMENT 'User Direct lane disagreed with judge',
    created_at              TIMESTAMP NOT NULL COMMENT 'Row created in Lakebase',
    updated_at              TIMESTAMP NOT NULL COMMENT 'Last update in Lakebase',
    synced_at               TIMESTAMP COMMENT 'Last UC sync timestamp'
)
USING DELTA
COMMENT 'Per-turn routing metadata for leadership — no message bodies'
TBLPROPERTIES (
    'delta.feature.allowColumnDefaults' = 'supported',
    'source_system' = 'lakebase',
    'source_table' = 'app.turn_routing',
    'data_classification' = 'internal'
);

ALTER TABLE dev_llm_chat.analytics.turn_routing_summary SET TAGS (
    'environment' = 'dev',
    'data_domain' = 'llm_task_chat_analytics',
    'data_classification' = 'internal',
    'source' = 'lakebase.app.turn_routing',
    'human_in_the_loop' = 'user_confirmed_tasks_separate'
);
