-- UC tags and sync stub (T8)
-- Persona: Unity Catalog | Environment: dev only
-- Classification aligned with security.mdc Data Classification table
-- Sync: NOT enabled — stub tags only (see docs/uc-sync.md)
-- Must not: prod sync pipelines (AML.TA0012)

ALTER CATALOG dev_llm_chat SET TAGS (
    'environment' = 'dev',
    'app' = 'llm-task-chat-app',
    'classification_policy' = 'per_table_tag'
);

ALTER SCHEMA dev_llm_chat.analytics SET TAGS (
    'environment' = 'dev',
    'data_domain' = 'llm_task_chat_analytics',
    'sync_enabled' = 'false',
    'trust_boundary' = 'llm_untrusted_when_synced'
);

-- Planned Lakebase → UC sync targets (tables not created in T8):
--   dev_llm_chat.analytics.chat_sessions   ← app.chat_sessions   | tag: data_classification = internal
--   dev_llm_chat.analytics.messages         ← app.messages         | tag: data_classification = internal
--   dev_llm_chat.analytics.task_proposals  ← app.task_proposals   | tag: data_classification = confidential
--   dev_llm_chat.analytics.tasks           ← app.tasks            | tag: data_classification = confidential
