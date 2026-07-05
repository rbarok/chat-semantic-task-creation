"""Lakebase Postgres access for confirmed tasks (INSERT after user gate)."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Iterator
from uuid import UUID

import psycopg

from repositories.messages import ConnectionFactory, default_connection_factory


@dataclass(frozen=True)
class TaskRow:
    id: UUID
    proposal_id: UUID | None
    user_id: str
    title: str
    description: str | None
    status: str
    confirmed_at: datetime
    created_at: datetime
    updated_at: datetime


class TaskRepository:
    """Parameterized INSERT/SELECT for app.tasks."""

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

    def create_task(
        self,
        *,
        user_id: str,
        title: str,
        description: str | None,
        proposal_id: UUID | None = None,
    ) -> TaskRow:
        with self._connection() as conn:
            row = conn.execute(
                """
                INSERT INTO app.tasks (proposal_id, user_id, title, description, status)
                VALUES (%s, %s, %s, %s, 'open')
                RETURNING id, proposal_id, user_id, title, description, status,
                          confirmed_at, created_at, updated_at
                """,
                (proposal_id, user_id, title, description),
            ).fetchone()
        assert row is not None
        return _row_to_task(row)

    def get_task(self, task_id: UUID) -> TaskRow | None:
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT id, proposal_id, user_id, title, description, status,
                       confirmed_at, created_at, updated_at
                FROM app.tasks
                WHERE id = %s
                """,
                (task_id,),
            ).fetchone()
        return _row_to_task(row) if row else None


def _row_to_task(row: dict) -> TaskRow:
    return TaskRow(
        id=row["id"],
        proposal_id=row["proposal_id"],
        user_id=row["user_id"],
        title=row["title"],
        description=row["description"],
        status=row["status"],
        confirmed_at=row["confirmed_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
