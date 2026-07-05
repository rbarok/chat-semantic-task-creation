"""Write paths for pulse temperature tables."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

import psycopg

from services.pulse_events import PulseEventDraft
from services.pulse_integrator import BucketScalars, analyzer_version


class PulseTemperatureWrites:
    def upsert_timeseries(
        self,
        session_id: UUID,
        bucket_start: datetime,
        bucket_end: datetime,
        scalars: BucketScalars,
    ) -> UUID:
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO app.pulse_timeseries (
                    session_id, bucket_start, bucket_end,
                    velocity_index, tension_index, frustration, fear, confidence,
                    queue_pressure, temperature,
                    decision_latency, override_rate, mood_decision_gap,
                    message_count, turn_count, analyzer_version
                ) VALUES (
                    %s, %s, %s,
                    %s, %s, %s, %s, %s,
                    %s, %s,
                    %s, %s, %s,
                    %s, %s, %s
                )
                ON CONFLICT (session_id, bucket_start) DO UPDATE SET
                    bucket_end = EXCLUDED.bucket_end,
                    velocity_index = EXCLUDED.velocity_index,
                    tension_index = EXCLUDED.tension_index,
                    frustration = EXCLUDED.frustration,
                    fear = EXCLUDED.fear,
                    confidence = EXCLUDED.confidence,
                    queue_pressure = EXCLUDED.queue_pressure,
                    temperature = EXCLUDED.temperature,
                    decision_latency = EXCLUDED.decision_latency,
                    override_rate = EXCLUDED.override_rate,
                    mood_decision_gap = EXCLUDED.mood_decision_gap,
                    message_count = EXCLUDED.message_count,
                    turn_count = EXCLUDED.turn_count,
                    analyzer_version = EXCLUDED.analyzer_version
                RETURNING id
                """,
                (
                    session_id,
                    bucket_start,
                    bucket_end,
                    scalars.velocity_index,
                    scalars.tension_index,
                    scalars.frustration,
                    scalars.fear,
                    scalars.confidence,
                    scalars.queue_pressure,
                    scalars.temperature,
                    scalars.decision_latency,
                    scalars.override_rate,
                    scalars.mood_decision_gap,
                    scalars.message_count,
                    scalars.turn_count,
                    analyzer_version(),
                ),
            ).fetchone()
            conn.commit()
        assert row is not None
        return row["id"]

    def insert_events(self, session_id: UUID, events: list[PulseEventDraft]) -> int:
        if not events:
            return 0
        with self._connect() as conn:
            for event in events:
                conn.execute(
                    """
                    INSERT INTO app.pulse_events (
                        session_id, event_at, event_type, summary,
                        dimension, delta, suggestion_kind, bucket_start
                    ) VALUES (%s, NOW(), %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        session_id,
                        event.event_type,
                        event.summary,
                        event.dimension,
                        event.delta,
                        event.suggestion_kind,
                        event.bucket_start,
                    ),
                )
            conn.commit()
        return len(events)

    def upsert_currents(
        self,
        session_id: UUID,
        currents: list[tuple[str, str, list[str]]],
    ) -> None:
        if not currents:
            return
        with self._connect() as conn:
            for title, summary, tags in currents:
                conn.execute(
                    """
                    INSERT INTO app.semantic_currents (
                        session_id, title, summary, concept_tags, status, turn_count, last_seen_at
                    ) VALUES (%s, %s, %s, %s::jsonb, 'active', 1, NOW())
                    ON CONFLICT (session_id, title) DO UPDATE SET
                        last_seen_at = NOW(),
                        turn_count = app.semantic_currents.turn_count + 1,
                        status = 'active',
                        summary = EXCLUDED.summary,
                        updated_at = NOW()
                    """,
                    (session_id, title, summary, psycopg.types.json.Json(tags)),
                )
            conn.commit()
