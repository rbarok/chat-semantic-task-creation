"""Lakebase queue for async judge + MLflow sidecar orchestration."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterator
from uuid import UUID

import psycopg

from repositories.lakebase_connect import ConnectionFactory, default_connection_factory

QueueStatus = str


@dataclass(frozen=True)
class TurnEvalQueueRow:
    id: UUID
    session_id: UUID
    user_message_id: UUID
    assistant_message_id: UUID
    turn_index: int
    status: QueueStatus
    capture_proposed_task: bool
    capture_task_title: str | None
    capture_task_description: str | None
    capture_endpoint: str | None
    capture_latency_ms: float | None
    capture_prompt_tokens: int | None
    capture_completion_tokens: int | None
    judge_routing: str | None
    mlflow_run_id: str | None
    retry_count: int
    error_message: str | None
    judge_completed_at: datetime | None
    mlflow_completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TurnEvalQueueRepository:
    """Parameterized access for app.turn_eval_queue."""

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

    def enqueue_turn(
        self,
        *,
        session_id: UUID,
        user_message_id: UUID,
        assistant_message_id: UUID,
        turn_index: int,
        capture_proposed_task: bool = False,
        capture_task_title: str | None = None,
        capture_task_description: str | None = None,
        capture_endpoint: str | None = None,
        capture_latency_ms: float | None = None,
        capture_prompt_tokens: int | None = None,
        capture_completion_tokens: int | None = None,
    ) -> TurnEvalQueueRow:
        with self._connection() as conn:
            row = conn.execute(
                """
                INSERT INTO app.turn_eval_queue (
                    session_id,
                    user_message_id,
                    assistant_message_id,
                    turn_index,
                    status,
                    capture_proposed_task,
                    capture_task_title,
                    capture_task_description,
                    capture_endpoint,
                    capture_latency_ms,
                    capture_prompt_tokens,
                    capture_completion_tokens
                )
                VALUES (%s, %s, %s, %s, 'pending_judge', %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (session_id, user_message_id) DO UPDATE
                SET updated_at = NOW()
                RETURNING id, session_id, user_message_id, assistant_message_id,
                          turn_index, status, capture_proposed_task,
                          capture_task_title, capture_task_description,
                          capture_endpoint, capture_latency_ms,
                          capture_prompt_tokens, capture_completion_tokens,
                          judge_routing, mlflow_run_id, retry_count, error_message,
                          judge_completed_at, mlflow_completed_at, created_at, updated_at
                """,
                (
                    session_id,
                    user_message_id,
                    assistant_message_id,
                    turn_index,
                    capture_proposed_task,
                    capture_task_title,
                    capture_task_description,
                    capture_endpoint,
                    capture_latency_ms,
                    capture_prompt_tokens,
                    capture_completion_tokens,
                ),
            ).fetchone()
        assert row is not None
        return _row_to_queue(row)

    def claim_pending_judge(self, *, limit: int = 1) -> list[TurnEvalQueueRow]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                UPDATE app.turn_eval_queue
                SET status = 'processing_judge', updated_at = NOW()
                WHERE id IN (
                    SELECT id
                    FROM app.turn_eval_queue
                    WHERE status = 'pending_judge'
                    ORDER BY created_at ASC
                    FOR UPDATE SKIP LOCKED
                    LIMIT %s
                )
                RETURNING id, session_id, user_message_id, assistant_message_id,
                          turn_index, status, capture_proposed_task,
                          capture_task_title, capture_task_description,
                          capture_endpoint, capture_latency_ms,
                          capture_prompt_tokens, capture_completion_tokens,
                          judge_routing, mlflow_run_id, retry_count, error_message,
                          judge_completed_at, mlflow_completed_at, created_at, updated_at
                """,
                (limit,),
            ).fetchall()
        return [_row_to_queue(row) for row in rows]

    def mark_pending_mlflow(
        self,
        *,
        queue_id: UUID,
        judge_routing: str,
    ) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE app.turn_eval_queue
                SET status = 'pending_mlflow',
                    judge_routing = %s,
                    judge_completed_at = NOW(),
                    updated_at = NOW(),
                    error_message = NULL
                WHERE id = %s
                """,
                (judge_routing, queue_id),
            )

    def claim_pending_mlflow(self, *, limit: int = 1) -> list[TurnEvalQueueRow]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                UPDATE app.turn_eval_queue
                SET status = 'processing_mlflow', updated_at = NOW()
                WHERE id IN (
                    SELECT id
                    FROM app.turn_eval_queue
                    WHERE status = 'pending_mlflow'
                    ORDER BY judge_completed_at ASC NULLS LAST, created_at ASC
                    FOR UPDATE SKIP LOCKED
                    LIMIT %s
                )
                RETURNING id, session_id, user_message_id, assistant_message_id,
                          turn_index, status, capture_proposed_task,
                          capture_task_title, capture_task_description,
                          capture_endpoint, capture_latency_ms,
                          capture_prompt_tokens, capture_completion_tokens,
                          judge_routing, mlflow_run_id, retry_count, error_message,
                          judge_completed_at, mlflow_completed_at, created_at, updated_at
                """,
                (limit,),
            ).fetchall()
        return [_row_to_queue(row) for row in rows]

    def mark_done(
        self,
        *,
        queue_id: UUID,
        mlflow_run_id: str,
    ) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE app.turn_eval_queue
                SET status = 'done',
                    mlflow_run_id = %s,
                    mlflow_completed_at = NOW(),
                    updated_at = NOW(),
                    error_message = NULL
                WHERE id = %s
                """,
                (mlflow_run_id, queue_id),
            )

    def mark_failed(
        self,
        *,
        queue_id: UUID,
        error_message: str,
        increment_retry: bool = True,
    ) -> None:
        truncated = error_message[:500]
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE app.turn_eval_queue
                SET status = 'failed',
                    error_message = %s,
                    retry_count = CASE WHEN %s THEN retry_count + 1 ELSE retry_count END,
                    updated_at = NOW()
                WHERE id = %s
                """,
                (truncated, increment_retry, queue_id),
            )

    def get_by_session_user_message(
        self,
        *,
        session_id: UUID,
        user_message_id: UUID,
    ) -> TurnEvalQueueRow | None:
        with self._connection(read_only=True) as conn:
            row = conn.execute(
                """
                SELECT id, session_id, user_message_id, assistant_message_id,
                       turn_index, status, capture_proposed_task,
                       capture_task_title, capture_task_description,
                       capture_endpoint, capture_latency_ms,
                       capture_prompt_tokens, capture_completion_tokens,
                       judge_routing, mlflow_run_id, retry_count, error_message,
                       judge_completed_at, mlflow_completed_at, created_at, updated_at
                FROM app.turn_eval_queue
                WHERE session_id = %s AND user_message_id = %s
                """,
                (session_id, user_message_id),
            ).fetchone()
        if row is None:
            return None
        return _row_to_queue(row)

    def requeue_for_mlflow(self, *, queue_id: UUID) -> None:
        """Re-flag queue row when Direct lane updates user_action (sidecar re-process)."""
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE app.turn_eval_queue
                SET status = 'pending_mlflow',
                    mlflow_run_id = NULL,
                    mlflow_completed_at = NULL,
                    updated_at = NOW()
                WHERE id = %s
                  AND status = 'done'
                """,
                (queue_id,),
            )


def _row_to_queue(row: dict[str, Any]) -> TurnEvalQueueRow:
    latency = row["capture_latency_ms"]
    return TurnEvalQueueRow(
        id=row["id"],
        session_id=row["session_id"],
        user_message_id=row["user_message_id"],
        assistant_message_id=row["assistant_message_id"],
        turn_index=row["turn_index"],
        status=row["status"],
        capture_proposed_task=row["capture_proposed_task"],
        capture_task_title=row["capture_task_title"],
        capture_task_description=row["capture_task_description"],
        capture_endpoint=row["capture_endpoint"],
        capture_latency_ms=float(latency) if latency is not None else None,
        capture_prompt_tokens=row["capture_prompt_tokens"],
        capture_completion_tokens=row["capture_completion_tokens"],
        judge_routing=row["judge_routing"],
        mlflow_run_id=row["mlflow_run_id"],
        retry_count=row["retry_count"],
        error_message=row["error_message"],
        judge_completed_at=row["judge_completed_at"],
        mlflow_completed_at=row["mlflow_completed_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
