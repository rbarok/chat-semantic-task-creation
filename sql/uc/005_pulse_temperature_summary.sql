-- UC analytics: pulse temperature summary (Phase 5 — T80)
-- Persona: Unity Catalog
-- Classification: internal — bucket scalars + event counts only; no user text
-- UC objects: dev_llm_chat.analytics.pulse_temperature_summary

CREATE TABLE IF NOT EXISTS dev_llm_chat.analytics.pulse_temperature_summary (
    session_ref         STRING NOT NULL COMMENT 'Opaque session reference — not raw UUID',
    bucket_start        TIMESTAMP NOT NULL,
    bucket_end          TIMESTAMP NOT NULL,
    velocity_index      DOUBLE,
    tension_index       DOUBLE,
    frustration         DOUBLE,
    fear                DOUBLE,
    confidence          DOUBLE,
    queue_pressure      DOUBLE,
    temperature         DOUBLE,
    decision_latency    DOUBLE,
    override_rate       DOUBLE,
    mood_decision_gap   DOUBLE,
    message_count       INT,
    turn_count          INT,
    event_count         INT NOT NULL DEFAULT 0,
    synced_at           TIMESTAMP NOT NULL
)
USING DELTA
COMMENT 'Phase 5 temperature bucket scalars — metadata only, no message bodies'
TBLPROPERTIES (
    'delta.feature.allowColumnDefaults' = 'supported',
    'source_system' = 'lakebase',
    'source_table' = 'app.pulse_timeseries',
    'data_classification' = 'internal'
);

ALTER TABLE dev_llm_chat.analytics.pulse_temperature_summary SET TAGS (
    'environment' = 'dev',
    'data_domain' = 'llm_task_chat_analytics',
    'data_classification' = 'internal',
    'source' = 'lakebase.app.pulse_timeseries'
);
