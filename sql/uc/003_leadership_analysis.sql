-- UC DDL: leadership conversation analysis (Phase 2 — T36)
-- Persona: Unity Catalog | Environment: dev only
-- UC objects: dev_llm_chat.analytics.conversation_analysis
-- Source (sync T37): app.conversation_analysis on Lakebase (dev instance)
-- Classification: confidential — full message text + judge rationale (security.mdc)
-- Must not: prod catalog; unclassified confidential columns (AML.TA0010, AML.TA0012)
-- Human-in-the-loop: read-only analytics copy — no path to app.tasks (AML.TA0011)

CREATE TABLE IF NOT EXISTS dev_llm_chat.analytics.conversation_analysis (
    id                   STRING NOT NULL COMMENT 'Lakebase row UUID',
    session_id           STRING NOT NULL COMMENT 'FK to app.chat_sessions',
    user_message_id      STRING COMMENT 'FK to app.messages (user turn)',
    assistant_message_id STRING COMMENT 'FK to app.messages (assistant turn)',
    user_content         STRING NOT NULL COMMENT 'Confidential — full user message text',
    assistant_content    STRING NOT NULL COMMENT 'Confidential — full assistant reply text',
    is_assignable_task   BOOLEAN NOT NULL COMMENT 'Always true in synced rows (judge-flagged only)',
    confidence           DECIMAL(4, 3) NOT NULL COMMENT 'Judge confidence 0–1',
    sentiment_polarity   STRING NOT NULL COMMENT 'positive | neutral | negative',
    themes               ARRAY<STRING> NOT NULL COMMENT 'Judge theme labels (0–5)',
    rationale            STRING NOT NULL COMMENT 'Confidential — judge assignability rationale',
    suggested_title      STRING COMMENT 'Judge-suggested task title',
    mlflow_run_id        STRING COMMENT 'MLflow eval run id when logged',
    created_at           TIMESTAMP NOT NULL COMMENT 'Row created in Lakebase',
    synced_at            TIMESTAMP COMMENT 'Last UC sync timestamp (T37 job)'
)
USING DELTA
COMMENT 'Judge-flagged chat turns for leadership analytics — sync from Lakebase app.conversation_analysis'
TBLPROPERTIES (
    'delta.feature.allowColumnDefaults' = 'supported',
    'source_system' = 'lakebase',
    'source_table' = 'app.conversation_analysis',
    'data_classification' = 'confidential'
);

-- Table-level governance tags
ALTER TABLE dev_llm_chat.analytics.conversation_analysis SET TAGS (
    'environment' = 'dev',
    'data_domain' = 'llm_task_chat_analytics',
    'data_classification' = 'confidential',
    'source' = 'lakebase.app.conversation_analysis',
    'trust_boundary' = 'llm_untrusted_when_synced',
    'human_in_the_loop' = 'possible_task_only_not_confirmed_tasks'
);

-- Column-level classification (confidential text surfaces)
ALTER TABLE dev_llm_chat.analytics.conversation_analysis
    ALTER COLUMN user_content SET TAGS ('data_classification' = 'confidential');
ALTER TABLE dev_llm_chat.analytics.conversation_analysis
    ALTER COLUMN assistant_content SET TAGS ('data_classification' = 'confidential');
ALTER TABLE dev_llm_chat.analytics.conversation_analysis
    ALTER COLUMN rationale SET TAGS ('data_classification' = 'confidential');

-- Leadership / analytics reader persona — SELECT only (no writes)
-- Prerequisite: create UC group (or replace principal) in workspace, then uncomment:
--   CREATE GROUP IF NOT EXISTS llm_chat_leadership_reader;
-- GRANT USE CATALOG ON CATALOG dev_llm_chat TO `llm_chat_leadership_reader`;
-- GRANT USE SCHEMA ON SCHEMA dev_llm_chat.analytics TO `llm_chat_leadership_reader`;
-- GRANT SELECT ON TABLE dev_llm_chat.analytics.conversation_analysis TO `llm_chat_leadership_reader`;
