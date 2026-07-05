"""Lakebase unified per-turn routing — capture, judge, user precedence."""

from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterator
from uuid import UUID

import psycopg
from psycopg.types.json import Json

from llm.judge_parser import JudgeResult
from repositories.lakebase_connect import ConnectionFactory, default_connection_factory

UserAction = str


def compute_capture_judge_agreement(
    *,
    capture_proposed_task: bool,
    judge_assignable: bool | None,
) -> bool | None:
    if judge_assignable is None:
        return None
    return capture_proposed_task == judge_assignable


def compute_user_overrides_judge(
    *,
    user_action: UserAction,
    judge_assignable: bool | None,
) -> bool | None:
    """User Direct lane wins over judge when actions contradict judge assignability."""
    if judge_assignable is None or user_action not in ("accepted", "rejected"):
        return None
    if user_action == "accepted":
        return not judge_assignable
    return judge_assignable


@dataclass(frozen=True)
class TurnRoutingRow:
    id: UUID
    session_id: UUID
    user_message_id: UUID
    assistant_message_id: UUID
    turn_index: int
    capture_proposed_task: bool
    capture_task_title: str | None
    capture_task_description: str | None
    judge_assignable: bool | None
    judge_confidence: float | None
    judge_sentiment: str | None
    judge_suggested_title: str | None
    judge_themes: list[str]
    judge_rationale: str | None
    judge_endpoint: str | None
    judge_latency_ms: float | None
    capture_judge_agreement: bool | None
    judge_routing: str | None
    user_action: UserAction | None
    authoritative_decision: str
    user_overrides_judge: bool | None
    analysis_id: UUID | None
    mlflow_run_id: str | None
    created_at: datetime
    updated_at: datetime


class TurnRoutingRepository:
    """Parameterized access for app.turn_routing."""

    def __init__(self, connection_factory: ConnectionFactory | None = None) -> None:
        self._connection_factory = connection_factory or default_connection_factory()

    @contextmanager
    def _connection(self, *, read_only: bool = False) -> Iterator[psycopg.Connection]:
        conn = self._connection_factory()
        try:
            yield conn
            if not read_only:
                conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def upsert_from_judge(
        self,
        *,
        session_id: UUID,
        user_message_id: UUID,
        assistant_message_id: UUID,
        turn_index: int,
        capture_proposed_task: bool,
        capture_task_title: str | None,
        capture_task_description: str | None,
        judge_result: JudgeResult | None,
        judge_routing: str,
        judge_endpoint: str | None = None,
        judge_latency_ms: float | None = None,
        analysis_id: UUID | None = None,
    ) -> TurnRoutingRow:
        judge_assignable = judge_result.is_assignable_task if judge_result else None
        agreement = compute_capture_judge_agreement(
            capture_proposed_task=capture_proposed_task,
            judge_assignable=judge_assignable,
        )
        with self._connection() as conn:
            row = conn.execute(
                """
                INSERT INTO app.turn_routing (
                    session_id,
                    user_message_id,
                    assistant_message_id,
                    turn_index,
                    capture_proposed_task,
                    capture_task_title,
                    capture_task_description,
                    judge_assignable,
                    judge_confidence,
                    judge_sentiment,
                    judge_suggested_title,
                    judge_themes,
                    judge_rationale,
                    judge_endpoint,
                    judge_latency_ms,
                    capture_judge_agreement,
                    judge_routing,
                    analysis_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (session_id, user_message_id) DO UPDATE
                SET judge_assignable = EXCLUDED.judge_assignable,
                    judge_confidence = EXCLUDED.judge_confidence,
                    judge_sentiment = EXCLUDED.judge_sentiment,
                    judge_suggested_title = EXCLUDED.judge_suggested_title,
                    judge_themes = EXCLUDED.judge_themes,
                    judge_rationale = EXCLUDED.judge_rationale,
                    judge_endpoint = EXCLUDED.judge_endpoint,
                    judge_latency_ms = EXCLUDED.judge_latency_ms,
                    capture_judge_agreement = EXCLUDED.capture_judge_agreement,
                    judge_routing = EXCLUDED.judge_routing,
                    analysis_id = COALESCE(EXCLUDED.analysis_id, app.turn_routing.analysis_id),
                    updated_at = NOW()
                RETURNING id, session_id, user_message_id, assistant_message_id,
                          turn_index, capture_proposed_task, capture_task_title,
                          capture_task_description, judge_assignable, judge_confidence,
                          judge_sentiment, judge_suggested_title, judge_themes,
                          judge_rationale, judge_endpoint, judge_latency_ms,
                          capture_judge_agreement, judge_routing, user_action,
                          authoritative_decision, user_overrides_judge,
                          analysis_id, mlflow_run_id, created_at, updated_at
                """,
                (
                    session_id,
                    user_message_id,
                    assistant_message_id,
                    turn_index,
                    capture_proposed_task,
                    capture_task_title,
                    capture_task_description,
                    judge_assignable,
                    judge_result.confidence if judge_result else None,
                    judge_result.sentiment_polarity if judge_result else None,
                    judge_result.suggested_title if judge_result else None,
                    Json(judge_result.themes if judge_result else []),
                    judge_result.rationale if judge_result else None,
                    judge_endpoint,
                    judge_latency_ms,
                    agreement,
                    judge_routing,
                    analysis_id,
                ),
            ).fetchone()
        assert row is not None
        return _row_to_routing(row)

    def patch_user_action(
        self,
        *,
        session_id: UUID,
        user_message_id: UUID,
        user_action: UserAction,
    ) -> TurnRoutingRow | None:
        with self._connection(read_only=True) as conn:
            existing = conn.execute(
                """
                SELECT id, judge_assignable
                FROM app.turn_routing
                WHERE session_id = %s AND user_message_id = %s
                """,
                (session_id, user_message_id),
            ).fetchone()

        if existing is None:
            return None

        overrides = compute_user_overrides_judge(
            user_action=user_action,
            judge_assignable=existing["judge_assignable"],
        )

        with self._connection() as conn:
            row = conn.execute(
                """
                UPDATE app.turn_routing
                SET user_action = %s,
                    authoritative_decision = 'user',
                    user_overrides_judge = %s,
                    updated_at = NOW()
                WHERE session_id = %s AND user_message_id = %s
                RETURNING id, session_id, user_message_id, assistant_message_id,
                          turn_index, capture_proposed_task, capture_task_title,
                          capture_task_description, judge_assignable, judge_confidence,
                          judge_sentiment, judge_suggested_title, judge_themes,
                          judge_rationale, judge_endpoint, judge_latency_ms,
                          capture_judge_agreement, judge_routing, user_action,
                          authoritative_decision, user_overrides_judge,
                          analysis_id, mlflow_run_id, created_at, updated_at
                """,
                (user_action, overrides, session_id, user_message_id),
            ).fetchone()
        assert row is not None
        return _row_to_routing(row)

    def patch_mlflow_run_id(
        self,
        *,
        session_id: UUID,
        user_message_id: UUID,
        mlflow_run_id: str,
    ) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE app.turn_routing
                SET mlflow_run_id = %s, updated_at = NOW()
                WHERE session_id = %s
                  AND user_message_id = %s
                  AND mlflow_run_id IS NULL
                """,
                (mlflow_run_id, session_id, user_message_id),
            )

    def set_mlflow_run_id(
        self,
        *,
        session_id: UUID,
        user_message_id: UUID,
        mlflow_run_id: str,
    ) -> None:
        """Always update mlflow_run_id (sidecar re-process after Direct lane)."""
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE app.turn_routing
                SET mlflow_run_id = %s, updated_at = NOW()
                WHERE session_id = %s AND user_message_id = %s
                """,
                (mlflow_run_id, session_id, user_message_id),
            )

    def get_by_id(
        self,
        *,
        routing_id: UUID,
    ) -> TurnRoutingRow | None:
        with self._connection(read_only=True) as conn:
            row = conn.execute(
                """
                SELECT id, session_id, user_message_id, assistant_message_id,
                       turn_index, capture_proposed_task, capture_task_title,
                       capture_task_description, judge_assignable, judge_confidence,
                       judge_sentiment, judge_suggested_title, judge_themes,
                       judge_rationale, judge_endpoint, judge_latency_ms,
                       capture_judge_agreement, judge_routing, user_action,
                       authoritative_decision, user_overrides_judge,
                       analysis_id, mlflow_run_id, created_at, updated_at
                FROM app.turn_routing
                WHERE id = %s
                """,
                (routing_id,),
            ).fetchone()
        if row is None:
            return None
        return _row_to_routing(row)

    def resolve_routing_id(self, turn_ref: str) -> UUID | None:
        """Resolve opaque turn ref against recent routing rows (leadership Review API)."""
        from services.session_ref import matches_opaque_ref

        with self._connection(read_only=True) as conn:
            rows = conn.execute(
                """
                SELECT id FROM app.turn_routing
                ORDER BY updated_at DESC
                LIMIT 500
                """
            ).fetchall()
        for row in rows:
            routing_id = row["id"]
            if matches_opaque_ref(routing_id, turn_ref):
                return routing_id
        return None

    def get_by_session_user_message(
        self,
        *,
        session_id: UUID,
        user_message_id: UUID,
    ) -> TurnRoutingRow | None:
        with self._connection(read_only=True) as conn:
            row = conn.execute(
                """
                SELECT id, session_id, user_message_id, assistant_message_id,
                       turn_index, capture_proposed_task, capture_task_title,
                       capture_task_description, judge_assignable, judge_confidence,
                       judge_sentiment, judge_suggested_title, judge_themes,
                       judge_rationale, judge_endpoint, judge_latency_ms,
                       capture_judge_agreement, judge_routing, user_action,
                       authoritative_decision, user_overrides_judge,
                       analysis_id, mlflow_run_id, created_at, updated_at
                FROM app.turn_routing
                WHERE session_id = %s AND user_message_id = %s
                """,
                (session_id, user_message_id),
            ).fetchone()
        if row is None:
            return None
        return _row_to_routing(row)

    def get_by_assistant_message(
        self,
        *,
        session_id: UUID,
        assistant_message_id: UUID,
    ) -> TurnRoutingRow | None:
        with self._connection(read_only=True) as conn:
            row = conn.execute(
                """
                SELECT id, session_id, user_message_id, assistant_message_id,
                       turn_index, capture_proposed_task, capture_task_title,
                       capture_task_description, judge_assignable, judge_confidence,
                       judge_sentiment, judge_suggested_title, judge_themes,
                       judge_rationale, judge_endpoint, judge_latency_ms,
                       capture_judge_agreement, judge_routing, user_action,
                       authoritative_decision, user_overrides_judge,
                       analysis_id, mlflow_run_id, created_at, updated_at
                FROM app.turn_routing
                WHERE session_id = %s AND assistant_message_id = %s
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (session_id, assistant_message_id),
            ).fetchone()
        if row is None:
            return None
        return _row_to_routing(row)

    def get_latest_unresolved(
        self,
        *,
        session_id: UUID,
    ) -> TurnRoutingRow | None:
        with self._connection(read_only=True) as conn:
            row = conn.execute(
                """
                SELECT id, session_id, user_message_id, assistant_message_id,
                       turn_index, capture_proposed_task, capture_task_title,
                       capture_task_description, judge_assignable, judge_confidence,
                       judge_sentiment, judge_suggested_title, judge_themes,
                       judge_rationale, judge_endpoint, judge_latency_ms,
                       capture_judge_agreement, judge_routing, user_action,
                       authoritative_decision, user_overrides_judge,
                       analysis_id, mlflow_run_id, created_at, updated_at
                FROM app.turn_routing
                WHERE session_id = %s AND user_action IS NULL
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (session_id,),
            ).fetchone()
        if row is None:
            return None
        return _row_to_routing(row)


def _row_to_routing(row: dict[str, Any]) -> TurnRoutingRow:
    themes = row["judge_themes"]
    if isinstance(themes, str):
        themes = json.loads(themes)
    judge_latency = row["judge_latency_ms"]
    confidence = row["judge_confidence"]
    return TurnRoutingRow(
        id=row["id"],
        session_id=row["session_id"],
        user_message_id=row["user_message_id"],
        assistant_message_id=row["assistant_message_id"],
        turn_index=row["turn_index"],
        capture_proposed_task=row["capture_proposed_task"],
        capture_task_title=row["capture_task_title"],
        capture_task_description=row["capture_task_description"],
        judge_assignable=row["judge_assignable"],
        judge_confidence=float(confidence) if confidence is not None else None,
        judge_sentiment=row["judge_sentiment"],
        judge_suggested_title=row["judge_suggested_title"],
        judge_themes=list(themes or []),
        judge_rationale=row["judge_rationale"],
        judge_endpoint=row["judge_endpoint"],
        judge_latency_ms=float(judge_latency) if judge_latency is not None else None,
        capture_judge_agreement=row["capture_judge_agreement"],
        judge_routing=row["judge_routing"],
        user_action=row["user_action"],
        authoritative_decision=row["authoritative_decision"],
        user_overrides_judge=row["user_overrides_judge"],
        analysis_id=row["analysis_id"],
        mlflow_run_id=row["mlflow_run_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
