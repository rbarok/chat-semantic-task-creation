"""Lakebase Postgres access for chat sessions and messages."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Iterator
from uuid import UUID

import psycopg

from repositories.lakebase_connect import ConnectionFactory, default_connection_factory


@dataclass(frozen=True)
class ChatMessageRow:
    id: UUID
    session_id: UUID
    role: str
    content: str
    created_at: datetime


class MessageRepository:
    """Parameterized CRUD for app.chat_sessions and app.messages."""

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

    def create_session(self, user_id: str, title: str | None = None) -> UUID:
        with self._connection() as conn:
            row = conn.execute(
                """
                INSERT INTO app.chat_sessions (user_id, title)
                VALUES (%s, %s)
                RETURNING id
                """,
                (user_id, title),
            ).fetchone()
        assert row is not None
        return row["id"]

    def touch_session(self, session_id: UUID) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE app.chat_sessions
                SET updated_at = NOW()
                WHERE id = %s
                """,
                (session_id,),
            )

    def insert_message(self, session_id: UUID, role: str, content: str) -> UUID:
        with self._connection() as conn:
            row = conn.execute(
                """
                INSERT INTO app.messages (session_id, role, content)
                VALUES (%s, %s, %s)
                RETURNING id
                """,
                (session_id, role, content),
            ).fetchone()
        assert row is not None
        return row["id"]

    def list_messages(self, session_id: UUID, *, limit: int = 100) -> list[ChatMessageRow]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, role, content, created_at
                FROM app.messages
                WHERE session_id = %s
                ORDER BY created_at
                LIMIT %s
                """,
                (session_id, limit),
            ).fetchall()
        return [
            ChatMessageRow(
                id=row["id"],
                session_id=row["session_id"],
                role=row["role"],
                content=row["content"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def delete_session(self, session_id: UUID) -> bool:
        """Delete session and governed child rows (tasks from session proposals first)."""
        with self._connection() as conn:
            conn.execute(
                """
                DELETE FROM app.tasks
                WHERE proposal_id IN (
                    SELECT id FROM app.task_proposals WHERE session_id = %s
                )
                """,
                (session_id,),
            )
            row = conn.execute(
                "DELETE FROM app.chat_sessions WHERE id = %s RETURNING id",
                (session_id,),
            ).fetchone()
        return row is not None

    def get_session_user_id(self, session_id: UUID) -> str | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT user_id FROM app.chat_sessions WHERE id = %s",
                (session_id,),
            ).fetchone()
        return row["user_id"] if row else None

    def resolve_session_id(self, session_ref: str) -> UUID | None:
        """Resolve opaque session ref against recent sessions (leadership APIs)."""
        from services.session_ref import RECENT_SESSION_SCAN_LIMIT, resolve_id_from_ref

        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT id FROM app.chat_sessions
                ORDER BY updated_at DESC
                LIMIT %s
                """,
                (RECENT_SESSION_SCAN_LIMIT,),
            ).fetchall()
        return resolve_id_from_ref(session_ref, [row["id"] for row in rows])
