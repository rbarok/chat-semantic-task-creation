-- Migration 008: Temperature layer — pulse timeseries, events, currents (Phase 5 — T71)
-- Persona: Lakebase
-- Classification: internal (scalars + generic summaries — no message bodies)
-- Lakebase objects: app.pulse_timeseries, app.pulse_events, app.semantic_currents, app.pulse_observations
-- Human-in-the-loop: NO triggers or functions that INSERT app.tasks (AML.TA0011)
-- Grants: sql/lakebase/grants_app_role.sql

CREATE TABLE IF NOT EXISTS app.pulse_timeseries (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id          UUID NOT NULL
        REFERENCES app.chat_sessions (id) ON DELETE CASCADE,
    bucket_start        TIMESTAMPTZ NOT NULL,
    bucket_end          TIMESTAMPTZ NOT NULL,

    velocity_index      NUMERIC(6, 4)
        CHECK (velocity_index IS NULL OR (velocity_index >= 0 AND velocity_index <= 1)),
    tension_index       NUMERIC(6, 4)
        CHECK (tension_index IS NULL OR (tension_index >= 0 AND tension_index <= 1)),
    frustration         NUMERIC(6, 4)
        CHECK (frustration IS NULL OR (frustration >= 0 AND frustration <= 1)),
    fear                NUMERIC(6, 4)
        CHECK (fear IS NULL OR (fear >= 0 AND fear <= 1)),
    confidence          NUMERIC(6, 4)
        CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    queue_pressure      NUMERIC(6, 4)
        CHECK (queue_pressure IS NULL OR (queue_pressure >= 0 AND queue_pressure <= 1)),
    temperature         NUMERIC(6, 4)
        CHECK (temperature IS NULL OR (temperature >= 0 AND temperature <= 1)),

    decision_latency    NUMERIC(12, 3),
    override_rate       NUMERIC(6, 4)
        CHECK (override_rate IS NULL OR (override_rate >= 0 AND override_rate <= 1)),
    mood_decision_gap   NUMERIC(6, 4)
        CHECK (mood_decision_gap IS NULL OR (mood_decision_gap >= 0 AND mood_decision_gap <= 1)),

    message_count       INTEGER NOT NULL DEFAULT 0
        CHECK (message_count >= 0),
    turn_count          INTEGER NOT NULL DEFAULT 0
        CHECK (turn_count >= 0),
    analyzer_version    TEXT NOT NULL DEFAULT 'v1',

    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_pulse_timeseries_session_bucket
        UNIQUE (session_id, bucket_start)
);

CREATE INDEX IF NOT EXISTS idx_pulse_timeseries_session_bucket
    ON app.pulse_timeseries (session_id, bucket_start DESC);

CREATE TABLE IF NOT EXISTS app.semantic_currents (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id          UUID NOT NULL
        REFERENCES app.chat_sessions (id) ON DELETE CASCADE,
    title               TEXT NOT NULL,
    summary             TEXT,
    concept_tags        JSONB NOT NULL DEFAULT '[]'::jsonb,
    status              TEXT NOT NULL DEFAULT 'emerging'
        CHECK (status IN ('emerging', 'active', 'fading')),
    turn_count          INTEGER NOT NULL DEFAULT 0
        CHECK (turn_count >= 0),
    linked_task_count   INTEGER NOT NULL DEFAULT 0
        CHECK (linked_task_count >= 0),
    first_seen_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_semantic_currents_session_status
    ON app.semantic_currents (session_id, status, last_seen_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS uq_semantic_currents_session_title
    ON app.semantic_currents (session_id, title);

CREATE TABLE IF NOT EXISTS app.pulse_events (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id          UUID NOT NULL
        REFERENCES app.chat_sessions (id) ON DELETE CASCADE,
    event_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    event_type          TEXT NOT NULL
        CHECK (event_type IN (
            'mood_shift',
            'tension_spike',
            'velocity_spike',
            'queue_surge',
            'current_emerged',
            'support_suggested',
            'task_suggestion',
            'decision_misalignment'
        )),
    summary             TEXT NOT NULL,
    dimension           TEXT,
    delta               NUMERIC(8, 4),
    suggestion_kind     TEXT
        CHECK (suggestion_kind IS NULL OR suggestion_kind IN (
            'slow_down', 'check_in', 'review_queue', 'consider_task'
        )),
    related_current_id  UUID
        REFERENCES app.semantic_currents (id) ON DELETE SET NULL,
    bucket_start        TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_pulse_events_session_at
    ON app.pulse_events (session_id, event_at DESC);

CREATE TABLE IF NOT EXISTS app.pulse_observations (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    timeseries_id       UUID NOT NULL
        REFERENCES app.pulse_timeseries (id) ON DELETE CASCADE,
    turn_routing_id     UUID
        REFERENCES app.turn_routing (id) ON DELETE SET NULL,
    weight              NUMERIC(6, 4) NOT NULL DEFAULT 1.0
        CHECK (weight >= 0 AND weight <= 1),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_pulse_observations_timeseries
    ON app.pulse_observations (timeseries_id);
