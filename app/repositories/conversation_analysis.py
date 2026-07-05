"""Lakebase Postgres access for judge-flagged conversation analysis."""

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
from llm.persist_policy import should_persist_analysis
from repositories.lakebase_connect import ConnectionFactory, default_connection_factory


@dataclass(frozen=True)
class ConversationAnalysisRow:
    id: UUID
    session_id: UUID
    user_message_id: UUID | None
    assistant_message_id: UUID | None
    user_content: str
    assistant_content: str
    is_assignable_task: bool
    confidence: float
    sentiment_polarity: str
    themes: list[str]
    rationale: str
    suggested_title: str | None
    mlflow_run_id: str | None
    created_at: datetime


class ConversationAnalysisRepository:
    """Parameterized read/insert for app.conversation_analysis."""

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

    def list_flagged_turns(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ConversationAnalysisRow], int]:
        with self._connection(read_only=True) as conn:
            total_row = conn.execute(
                "SELECT COUNT(*) AS total FROM app.conversation_analysis",
            ).fetchone()
            rows = conn.execute(
                """
                SELECT id, session_id, user_message_id, assistant_message_id,
                       user_content, assistant_content, is_assignable_task,
                       confidence, sentiment_polarity, themes, rationale,
                       suggested_title, mlflow_run_id, created_at
                FROM app.conversation_analysis
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
                """,
                (limit, offset),
            ).fetchall()
        assert total_row is not None
        return [_row_to_analysis(row) for row in rows], int(total_row["total"])

    def insert_flagged_turn(
        self,
        *,
        session_id: UUID,
        user_message_id: UUID | None,
        assistant_message_id: UUID | None,
        user_content: str,
        assistant_content: str,
        judge_result: JudgeResult,
        mlflow_run_id: str | None = None,
    ) -> ConversationAnalysisRow:
        if not should_persist_analysis(judge_result):
            raise ValueError("judge result is not assignable; refusing analysis insert")

        with self._connection() as conn:
            row = conn.execute(
                """
                INSERT INTO app.conversation_analysis (
                    session_id,
                    user_message_id,
                    assistant_message_id,
                    user_content,
                    assistant_content,
                    is_assignable_task,
                    confidence,
                    sentiment_polarity,
                    themes,
                    rationale,
                    suggested_title,
                    mlflow_run_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, session_id, user_message_id, assistant_message_id,
                          user_content, assistant_content, is_assignable_task,
                          confidence, sentiment_polarity, themes, rationale,
                          suggested_title, mlflow_run_id, created_at
                """,
                (
                    session_id,
                    user_message_id,
                    assistant_message_id,
                    user_content,
                    assistant_content,
                    judge_result.is_assignable_task,
                    judge_result.confidence,
                    judge_result.sentiment_polarity,
                    Json(judge_result.themes),
                    judge_result.rationale,
                    judge_result.suggested_title,
                    mlflow_run_id,
                ),
            ).fetchone()
        assert row is not None
        return _row_to_analysis(row)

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
                UPDATE app.conversation_analysis
                SET mlflow_run_id = %s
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
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE app.conversation_analysis
                SET mlflow_run_id = %s
                WHERE session_id = %s AND user_message_id = %s
                """,
                (mlflow_run_id, session_id, user_message_id),
            )


def _row_to_analysis(row: dict[str, Any]) -> ConversationAnalysisRow:
    themes = row["themes"]
    if isinstance(themes, str):
        themes = json.loads(themes)
    return ConversationAnalysisRow(
        id=row["id"],
        session_id=row["session_id"],
        user_message_id=row["user_message_id"],
        assistant_message_id=row["assistant_message_id"],
        user_content=row["user_content"],
        assistant_content=row["assistant_content"],
        is_assignable_task=row["is_assignable_task"],
        confidence=float(row["confidence"]),
        sentiment_polarity=row["sentiment_polarity"],
        themes=list(themes),
        rationale=row["rationale"],
        suggested_title=row["suggested_title"],
        mlflow_run_id=row["mlflow_run_id"],
        created_at=row["created_at"],
    )
