"""Read paths for pulse temperature tables."""

from __future__ import annotations

from uuid import UUID

from repositories.pulse_temperature_models import (
    CompanySentimentSummary,
    PulseEventRow,
    SemanticCurrentRow,
    SessionPulseSummary,
    TimeseriesRow,
    parse_concept_tags,
    row_to_timeseries,
)
from services.pulse_integrator import BucketScalars


class PulseTemperatureReads:
    def list_sessions_with_pulse(self, *, limit: int = 50) -> list[SessionPulseSummary]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    cs.id AS session_id,
                    cs.title,
                    cs.updated_at,
                    pt.temperature AS latest_temperature,
                    pt.tension_index AS latest_tension
                FROM app.chat_sessions cs
                LEFT JOIN LATERAL (
                    SELECT temperature, tension_index
                    FROM app.pulse_timeseries
                    WHERE session_id = cs.id
                    ORDER BY bucket_start DESC
                    LIMIT 1
                ) pt ON TRUE
                ORDER BY cs.updated_at DESC
                LIMIT %s
                """,
                (limit,),
            ).fetchall()
        return [
            SessionPulseSummary(
                session_id=row["session_id"],
                title=row["title"],
                updated_at=row["updated_at"],
                latest_temperature=float(row["latest_temperature"])
                if row["latest_temperature"] is not None
                else None,
                latest_tension=float(row["latest_tension"]) if row["latest_tension"] is not None else None,
            )
            for row in rows
        ]

    def resolve_session_id(self, session_ref: str) -> UUID | None:
        from services.session_ref import RECENT_SESSION_SCAN_LIMIT, resolve_id_from_ref

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id FROM app.chat_sessions
                ORDER BY updated_at DESC
                LIMIT %s
                """,
                (RECENT_SESSION_SCAN_LIMIT,),
            ).fetchall()
        return resolve_id_from_ref(session_ref, [row["id"] for row in rows])

    def get_session_title(self, session_id: UUID) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT title FROM app.chat_sessions WHERE id = %s",
                (session_id,),
            ).fetchone()
        return row["title"] if row else None

    def latest_bucket_scalars(self, session_id: UUID) -> BucketScalars | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT velocity_index, tension_index, frustration, fear, confidence,
                       queue_pressure, temperature, decision_latency, override_rate,
                       mood_decision_gap, message_count, turn_count
                FROM app.pulse_timeseries
                WHERE session_id = %s
                ORDER BY bucket_start DESC
                LIMIT 1
                """,
                (session_id,),
            ).fetchone()
        if not row:
            return None
        return BucketScalars(
            velocity_index=float(row["velocity_index"] or 0),
            tension_index=float(row["tension_index"] or 0),
            frustration=float(row["frustration"] or 0),
            fear=float(row["fear"] or 0),
            confidence=float(row["confidence"] or 0),
            queue_pressure=float(row["queue_pressure"] or 0),
            temperature=float(row["temperature"] or 0),
            decision_latency=float(row["decision_latency"]) if row["decision_latency"] is not None else None,
            override_rate=float(row["override_rate"]) if row["override_rate"] is not None else None,
            mood_decision_gap=float(row["mood_decision_gap"] or 0),
            message_count=int(row["message_count"]),
            turn_count=int(row["turn_count"]),
        )

    def list_timeseries(self, session_id: UUID, *, limit: int = 48) -> list[TimeseriesRow]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT bucket_start, bucket_end,
                       velocity_index, tension_index, frustration, fear, confidence,
                       queue_pressure, temperature,
                       decision_latency, override_rate, mood_decision_gap,
                       message_count, turn_count
                FROM app.pulse_timeseries
                WHERE session_id = %s
                ORDER BY bucket_start ASC
                LIMIT %s
                """,
                (session_id, limit),
            ).fetchall()
        return [row_to_timeseries(r) for r in rows]

    def list_events(self, session_id: UUID, *, limit: int = 50) -> list[PulseEventRow]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT event_at, event_type, summary, dimension, delta, suggestion_kind
                FROM app.pulse_events
                WHERE session_id = %s
                ORDER BY event_at DESC
                LIMIT %s
                """,
                (session_id, limit),
            ).fetchall()
        return [
            PulseEventRow(
                event_at=r["event_at"],
                event_type=r["event_type"],
                summary=r["summary"],
                dimension=r["dimension"],
                delta=float(r["delta"]) if r["delta"] is not None else None,
                suggestion_kind=r["suggestion_kind"],
            )
            for r in rows
        ]

    def list_currents(self, session_id: UUID, *, limit: int = 10) -> list[SemanticCurrentRow]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT title, summary, concept_tags, status, turn_count,
                       linked_task_count, last_seen_at
                FROM app.semantic_currents
                WHERE session_id = %s AND status IN ('emerging', 'active')
                ORDER BY last_seen_at DESC
                LIMIT %s
                """,
                (session_id, limit),
            ).fetchall()
        return [
            SemanticCurrentRow(
                title=r["title"],
                summary=r["summary"],
                concept_tags=parse_concept_tags(r["concept_tags"]),
                status=r["status"],
                turn_count=int(r["turn_count"]),
                linked_task_count=int(r["linked_task_count"]),
                last_seen_at=r["last_seen_at"],
            )
            for r in rows
        ]

    def sessions_with_activity(self, *, limit: int = 20) -> list[UUID]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT m.session_id
                FROM app.messages m
                WHERE m.created_at > NOW() - INTERVAL '7 days'
                GROUP BY m.session_id
                ORDER BY MAX(m.created_at) DESC
                LIMIT %s
                """,
                (limit,),
            ).fetchall()
        return [r["session_id"] for r in rows]

    def sessions_needing_refresh(self, *, limit: int = 25) -> list[UUID]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT cs.id AS session_id
                FROM app.chat_sessions cs
                LEFT JOIN LATERAL (
                    SELECT MAX(bucket_end) AS last_bucket_end
                    FROM app.pulse_timeseries
                    WHERE session_id = cs.id
                ) pt ON TRUE
                WHERE pt.last_bucket_end IS NULL
                   OR cs.updated_at > pt.last_bucket_end
                ORDER BY cs.updated_at DESC
                LIMIT %s
                """,
                (limit,),
            ).fetchall()
        return [r["session_id"] for r in rows]

    def aggregate_session_summary(self) -> SessionPulseSummary | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                WITH latest AS (
                    SELECT DISTINCT ON (pt.session_id)
                        pt.session_id,
                        pt.temperature,
                        pt.tension_index,
                        pt.bucket_start
                    FROM app.pulse_timeseries pt
                    ORDER BY pt.session_id, pt.bucket_start DESC
                )
                SELECT
                    AVG(latest.temperature) AS latest_temperature,
                    AVG(latest.tension_index) AS latest_tension,
                    MAX(latest.bucket_start) AS updated_at,
                    COUNT(*) AS session_count
                FROM latest
                """
            ).fetchone()
        if not row or int(row["session_count"] or 0) == 0:
            return None
        return SessionPulseSummary(
            session_id=UUID(int=0),
            title=None,
            updated_at=row["updated_at"],
            latest_temperature=float(row["latest_temperature"])
            if row["latest_temperature"] is not None
            else None,
            latest_tension=float(row["latest_tension"]) if row["latest_tension"] is not None else None,
        )

    def company_sentiment_summary(self) -> CompanySentimentSummary | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                WITH latest AS (
                    SELECT DISTINCT ON (session_id)
                        temperature, tension_index, frustration, fear, confidence,
                        queue_pressure, velocity_index, bucket_start
                    FROM app.pulse_timeseries
                    ORDER BY session_id, bucket_start DESC
                )
                SELECT
                    COUNT(*)::int AS session_count,
                    MAX(bucket_start) AS updated_at,
                    AVG(temperature) AS temperature,
                    AVG(tension_index) AS tension_index,
                    AVG(frustration) AS frustration,
                    AVG(fear) AS fear,
                    AVG(confidence) AS confidence,
                    AVG(queue_pressure) AS queue_pressure,
                    AVG(velocity_index) AS velocity_index
                FROM latest
                """
            ).fetchone()
            theme_row = conn.execute(
                """
                SELECT COUNT(DISTINCT title)::int AS theme_count
                FROM app.semantic_currents
                WHERE status IN ('emerging', 'active')
                """
            ).fetchone()
        if not row or int(row["session_count"] or 0) == 0:
            return None

        def _float(value: object) -> float | None:
            return float(value) if value is not None else None

        return CompanySentimentSummary(
            session_count=int(row["session_count"]),
            updated_at=row["updated_at"],
            temperature=_float(row["temperature"]),
            tension_index=_float(row["tension_index"]),
            frustration=_float(row["frustration"]),
            fear=_float(row["fear"]),
            confidence=_float(row["confidence"]),
            queue_pressure=_float(row["queue_pressure"]),
            velocity_index=_float(row["velocity_index"]),
            active_theme_count=int(theme_row["theme_count"] or 0) if theme_row else 0,
        )

    def aggregate_efficiency(self) -> tuple[float | None, float | None, float | None]:
        with self._connect() as conn:
            row = conn.execute(
                """
                WITH latest AS (
                    SELECT DISTINCT ON (session_id)
                        decision_latency, override_rate, mood_decision_gap
                    FROM app.pulse_timeseries
                    ORDER BY session_id, bucket_start DESC
                )
                SELECT
                    AVG(decision_latency) FILTER (WHERE decision_latency IS NOT NULL) AS decision_latency,
                    AVG(override_rate) FILTER (WHERE override_rate IS NOT NULL) AS override_rate,
                    MAX(mood_decision_gap) FILTER (WHERE mood_decision_gap IS NOT NULL) AS mood_decision_gap
                FROM latest
                """
            ).fetchone()
        if not row:
            return None, None, None
        return (
            float(row["decision_latency"]) if row["decision_latency"] is not None else None,
            float(row["override_rate"]) if row["override_rate"] is not None else None,
            float(row["mood_decision_gap"]) if row["mood_decision_gap"] is not None else None,
        )

    def list_aggregate_timeseries(self, *, limit: int = 48) -> list[TimeseriesRow]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    bucket_start,
                    MAX(bucket_end) AS bucket_end,
                    AVG(velocity_index) AS velocity_index,
                    AVG(tension_index) AS tension_index,
                    AVG(frustration) AS frustration,
                    AVG(fear) AS fear,
                    AVG(confidence) AS confidence,
                    AVG(queue_pressure) AS queue_pressure,
                    AVG(temperature) AS temperature,
                    AVG(decision_latency) AS decision_latency,
                    AVG(override_rate) AS override_rate,
                    MAX(mood_decision_gap) AS mood_decision_gap,
                    SUM(message_count)::int AS message_count,
                    SUM(turn_count)::int AS turn_count
                FROM app.pulse_timeseries
                GROUP BY bucket_start
                ORDER BY bucket_start ASC
                LIMIT %s
                """,
                (limit,),
            ).fetchall()
        return [row_to_timeseries(r) for r in rows]

    def list_aggregate_events(self, *, limit: int = 50) -> list[PulseEventRow]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT event_at, event_type, summary, dimension, delta, suggestion_kind
                FROM app.pulse_events
                ORDER BY event_at DESC
                LIMIT %s
                """,
                (limit,),
            ).fetchall()
        return [
            PulseEventRow(
                event_at=r["event_at"],
                event_type=r["event_type"],
                summary=r["summary"],
                dimension=r["dimension"],
                delta=float(r["delta"]) if r["delta"] is not None else None,
                suggestion_kind=r["suggestion_kind"],
            )
            for r in rows
        ]

    def list_aggregate_currents(self, *, limit: int = 10) -> list[SemanticCurrentRow]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                WITH ranked AS (
                    SELECT title, summary, concept_tags, status, turn_count,
                           linked_task_count, last_seen_at,
                           ROW_NUMBER() OVER (
                               PARTITION BY title ORDER BY last_seen_at DESC
                           ) AS rn
                    FROM app.semantic_currents
                    WHERE status IN ('emerging', 'active')
                ),
                totals AS (
                    SELECT title,
                           SUM(turn_count)::int AS turn_count,
                           SUM(linked_task_count)::int AS linked_task_count,
                           MAX(last_seen_at) AS last_seen_at
                    FROM app.semantic_currents
                    WHERE status IN ('emerging', 'active')
                    GROUP BY title
                )
                SELECT r.title, r.summary, r.concept_tags, r.status,
                       t.turn_count, t.linked_task_count, t.last_seen_at
                FROM ranked r
                JOIN totals t ON t.title = r.title
                WHERE r.rn = 1
                ORDER BY t.last_seen_at DESC
                LIMIT %s
                """,
                (limit,),
            ).fetchall()
        return [
            SemanticCurrentRow(
                title=r["title"],
                summary=r["summary"],
                concept_tags=parse_concept_tags(r["concept_tags"]),
                status=r["status"],
                turn_count=int(r["turn_count"]),
                linked_task_count=int(r["linked_task_count"]),
                last_seen_at=r["last_seen_at"],
            )
            for r in rows
        ]
