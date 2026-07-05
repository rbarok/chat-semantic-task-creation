"""Lakebase Direct-lane eval events for MLflow sidecar (Phase 3 — T47/T48)."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterator
from uuid import UUID

import psycopg

from repositories.lakebase_connect import ConnectionFactory, default_connection_factory
from repositories.turn_eval_queue import TurnEvalQueueRepository
from repositories.turn_routing import TurnRoutingRepository, UserAction
from services.session_ref import opaque_ref

logger = logging.getLogger(__name__)

EventType = str


@dataclass(frozen=True)
class TurnEvalEventRow:
    id: UUID
    event_type: EventType
    status: str
    session_id: UUID
    task_id: UUID | None
    proposal_id: UUID | None
    turn_routing_id: UUID | None
    user_message_id: UUID | None
    user_action: UserAction | None
    authoritative_decision: str
    user_overrides_judge: bool | None
    mlflow_run_id: str | None
    retry_count: int
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class TurnEvalEventsRepository:
    """Parameterized access for app.turn_eval_events."""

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

    def insert_event(
        self,
        *,
        event_type: EventType,
        session_id: UUID,
        task_id: UUID | None = None,
        proposal_id: UUID | None = None,
        turn_routing_id: UUID | None = None,
        user_message_id: UUID | None = None,
        user_action: UserAction | None = None,
        authoritative_decision: str = "user",
        user_overrides_judge: bool | None = None,
    ) -> TurnEvalEventRow:
        with self._connection() as conn:
            row = conn.execute(
                """
                INSERT INTO app.turn_eval_events (
                    event_type,
                    status,
                    session_id,
                    task_id,
                    proposal_id,
                    turn_routing_id,
                    user_message_id,
                    user_action,
                    authoritative_decision,
                    user_overrides_judge
                )
                VALUES (%s, 'pending', %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, event_type, status, session_id, task_id, proposal_id,
                          turn_routing_id, user_message_id, user_action,
                          authoritative_decision, user_overrides_judge,
                          mlflow_run_id, retry_count, error_message,
                          created_at, updated_at
                """,
                (
                    event_type,
                    session_id,
                    task_id,
                    proposal_id,
                    turn_routing_id,
                    user_message_id,
                    user_action,
                    authoritative_decision,
                    user_overrides_judge,
                ),
            ).fetchone()
        assert row is not None
        return _row_to_event(row)

    def claim_pending(
        self,
        *,
        limit: int = 1,
        event_types: tuple[str, ...] = ("task_confirmed", "task_rejected", "user_action_updated"),
    ) -> list[TurnEvalEventRow]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                UPDATE app.turn_eval_events
                SET status = 'processing', updated_at = NOW()
                WHERE id IN (
                    SELECT id
                    FROM app.turn_eval_events
                    WHERE status = 'pending'
                      AND event_type = ANY(%s)
                    ORDER BY created_at ASC
                    FOR UPDATE SKIP LOCKED
                    LIMIT %s
                )
                RETURNING id, event_type, status, session_id, task_id, proposal_id,
                          turn_routing_id, user_message_id, user_action,
                          authoritative_decision, user_overrides_judge,
                          mlflow_run_id, retry_count, error_message,
                          created_at, updated_at
                """,
                (list(event_types), limit),
            ).fetchall()
        return [_row_to_event(row) for row in rows]

    def mark_done(
        self,
        *,
        event_id: UUID,
        mlflow_run_id: str,
    ) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE app.turn_eval_events
                SET status = 'done',
                    mlflow_run_id = %s,
                    updated_at = NOW(),
                    error_message = NULL
                WHERE id = %s
                """,
                (mlflow_run_id, event_id),
            )

    def mark_failed(
        self,
        *,
        event_id: UUID,
        error_message: str,
        increment_retry: bool = True,
    ) -> None:
        truncated = error_message[:500]
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE app.turn_eval_events
                SET status = 'failed',
                    error_message = %s,
                    retry_count = CASE WHEN %s THEN retry_count + 1 ELSE retry_count END,
                    updated_at = NOW()
                WHERE id = %s
                """,
                (truncated, increment_retry, event_id),
            )


def apply_direct_lane_user_action(
    *,
    session_id: UUID,
    user_action: UserAction,
    proposal_id: UUID | None = None,
    task_id: UUID | None = None,
    assistant_message_id: UUID | None = None,
    routing_repo: TurnRoutingRepository | None = None,
    queue_repo: TurnEvalQueueRepository | None = None,
    events_repo: TurnEvalEventsRepository | None = None,
) -> TurnEvalEventRow | None:
    """User Direct lane — highest precedence over judge; enqueue MLflow sidecar event."""
    routing_repo = routing_repo or TurnRoutingRepository()
    queue_repo = queue_repo or TurnEvalQueueRepository()
    events_repo = events_repo or TurnEvalEventsRepository()

    routing = None
    if assistant_message_id is not None:
        routing = routing_repo.get_by_assistant_message(
            session_id=session_id,
            assistant_message_id=assistant_message_id,
        )
    if routing is None:
        routing = routing_repo.get_latest_unresolved(session_id=session_id)

    patched = None
    if routing is not None:
        patched = routing_repo.patch_user_action(
            session_id=session_id,
            user_message_id=routing.user_message_id,
            user_action=user_action,
        )
        queue_row = queue_repo.get_by_session_user_message(
            session_id=session_id,
            user_message_id=routing.user_message_id,
        )
        if queue_row is not None and queue_row.status == "done":
            queue_repo.requeue_for_mlflow(queue_id=queue_row.id)

    event_type = (
        "task_confirmed"
        if user_action == "accepted"
        else "task_rejected"
        if user_action == "rejected"
        else "user_action_updated"
    )
    try:
        return events_repo.insert_event(
            event_type=event_type,
            session_id=session_id,
            task_id=task_id,
            proposal_id=proposal_id,
            turn_routing_id=patched.id if patched else (routing.id if routing else None),
            user_message_id=(
                patched.user_message_id if patched else (routing.user_message_id if routing else None)
            ),
            user_action=user_action,
            authoritative_decision="user",
            user_overrides_judge=patched.user_overrides_judge if patched else None,
        )
    except Exception:
        logger.warning(
            "turn_eval_events insert failed session_ref=%s action=%s",
            opaque_ref(session_id),
            user_action,
            exc_info=True,
        )
        return None


def _row_to_event(row: dict[str, Any]) -> TurnEvalEventRow:
    return TurnEvalEventRow(
        id=row["id"],
        event_type=row["event_type"],
        status=row["status"],
        session_id=row["session_id"],
        task_id=row["task_id"],
        proposal_id=row["proposal_id"],
        turn_routing_id=row["turn_routing_id"],
        user_message_id=row["user_message_id"],
        user_action=row["user_action"],
        authoritative_decision=row["authoritative_decision"],
        user_overrides_judge=row["user_overrides_judge"],
        mlflow_run_id=row["mlflow_run_id"],
        retry_count=row["retry_count"],
        error_message=row["error_message"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
