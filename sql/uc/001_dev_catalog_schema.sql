-- UC DDL: dev catalog and analytics schema (T7)
-- Persona: Unity Catalog | Environment: dev only
-- UC objects: dev_llm_chat.analytics
-- Must not: prod catalog names (AML.TA0012 / dev-only naming)

CREATE CATALOG IF NOT EXISTS dev_llm_chat
COMMENT 'Dev catalog for llm-task-chat-app — governed analytics (internal)';

CREATE SCHEMA IF NOT EXISTS dev_llm_chat.analytics
COMMENT 'Analytics schema stub — classification tags and sync in T8';
