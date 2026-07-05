"""Lakebase Postgres access for task proposals (no app.tasks writes)."""

from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterator
from uuid import UUID

import psycopg
from psycopg.types.json import Json

from repositories.messages import ConnectionFactory, default_connection_factory

ProposalStatus = str  # pending | accepted | rejected


@dataclass(frozen=True)
class TaskProposalRow:
    id: UUID
    session_id: UUID
    message_id: UUID | None
    title: str
    description: str | None
    payload: dict[str, Any] | None
    status: ProposalStatus
    created_at: datetime
    updated_at: datetime


class TaskProposalRepository:
    """Parameterized CRUD for app.task_proposals only."""

    def __init__(self, connection_factory: ConnectionFactory | None = None) -> None:
        self._connection_factory = connection_factory or default_connection_factory()

    @contextmanager
    def _connection(self) -> Iterator[psycopg.Connection]:
        conn = self._connection_factory()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def create_proposal(
        self,
        *,
        session_id: UUID,
        title: str,
        description: str | None = None,
        message_id: UUID | None = None,
        payload: dict[str, Any] | None = None,
    ) -> TaskProposalRow:
        with self._connection() as conn:
            row = conn.execute(
                """
                INSERT INTO app.task_proposals (
                    session_id, message_id, title, description, payload, status
                )
                VALUES (%s, %s, %s, %s, %s, 'pending')
                RETURNING id, session_id, message_id, title, description, payload,
                          status, created_at, updated_at
                """,
                (session_id, message_id, title, description, Json(payload) if payload else None),
            ).fetchone()
        assert row is not None
        return _row_to_proposal(row)

    def get_proposal(self, proposal_id: UUID) -> TaskProposalRow | None:
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT id, session_id, message_id, title, description, payload,
                       status, created_at, updated_at
                FROM app.task_proposals
                WHERE id = %s
                """,
                (proposal_id,),
            ).fetchone()
        return _row_to_proposal(row) if row else None

    def list_by_session(self, session_id: UUID) -> list[TaskProposalRow]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, message_id, title, description, payload,
                       status, created_at, updated_at
                FROM app.task_proposals
                WHERE session_id = %s
                ORDER BY created_at
                """,
                (session_id,),
            ).fetchall()
        return [_row_to_proposal(row) for row in rows]

    def update_status(self, proposal_id: UUID, status: ProposalStatus) -> TaskProposalRow | None:
        with self._connection() as conn:
            row = conn.execute(
                """
                UPDATE app.task_proposals
                SET status = %s, updated_at = NOW()
                WHERE id = %s
                RETURNING id, session_id, message_id, title, description, payload,
                          status, created_at, updated_at
                """,
                (status, proposal_id),
            ).fetchone()
        return _row_to_proposal(row) if row else None


def _row_to_proposal(row: dict[str, Any]) -> TaskProposalRow:
    payload = row["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    return TaskProposalRow(
        id=row["id"],
        session_id=row["session_id"],
        message_id=row["message_id"],
        title=row["title"],
        description=row["description"],
        payload=payload,
        status=row["status"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
