"""Leadership review inbox — read-only joins over turn_routing and related tables."""

from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterator
from uuid import UUID

import psycopg

from repositories.lakebase_connect import ConnectionFactory, default_connection_factory
from services.review_assignment import (
    AssignmentSource,
    DecisionStatus,
    compute_assignment_source,
    compute_decision_status,
)

DEFAULT_LIMIT = 30
MAX_LIMIT = 100


@dataclass(frozen=True)
class ReviewTurnRow:
    routing_id: UUID
    session_id: UUID
    turn_index: int
    user_message_preview: str | None
    assistant_message_preview: str | None
    capture_proposed_task: bool
    capture_task_title: str | None
    capture_task_description: str | None
    judge_assignable: bool | None
    judge_confidence: float | None
    judge_sentiment: str | None
    judge_suggested_title: str | None
    judge_themes: list[str]
    judge_rationale: str | None
    capture_judge_agreement: bool | None
    user_action: str | None
    authoritative_decision: str
    user_overrides_judge: bool | None
    proposal_id: UUID | None
    proposal_status: str | None
    confirmed_task_title: str | None
    assignment_source: AssignmentSource
    decision_status: DecisionStatus
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ReviewTurnsPage:
    turns: list[ReviewTurnRow]
    total: int
    limit: int
    offset: int


class ReviewTurnsRepository:
    def __init__(self, connection_factory: ConnectionFactory | None = None) -> None:
        self._connection_factory = connection_factory or default_connection_factory()

    @contextmanager
    def _connection(self, *, read_only: bool = True) -> Iterator[psycopg.Connection]:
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

    def list_turns(
        self,
        *,
        limit: int = DEFAULT_LIMIT,
        offset: int = 0,
        session_id: UUID | None = None,
        sentiment: str | None = None,
        judge_assignable: bool | None = None,
        awaiting_user: bool | None = None,
        assignment_source: AssignmentSource | None = None,
    ) -> ReviewTurnsPage:
        limit = max(1, min(limit, MAX_LIMIT))
        offset = max(0, offset)

        filters: list[str] = []
        params: list[Any] = []
        # Filter values are bound via %s placeholders — never interpolate user input.

        if session_id is not None:
            filters.append("tr.session_id = %s")
            params.append(session_id)
        if sentiment is not None:
            filters.append("tr.judge_sentiment = %s")
            params.append(sentiment)
        if judge_assignable is not None:
            filters.append("tr.judge_assignable IS NOT DISTINCT FROM %s")
            params.append(judge_assignable)
        if awaiting_user is True:
            filters.append(
                "tr.authoritative_decision = 'pending'"
                " AND (tr.capture_proposed_task OR tr.judge_assignable IS TRUE)"
            )
        elif awaiting_user is False:
            filters.append(
                "NOT (tr.authoritative_decision = 'pending'"
                " AND (tr.capture_proposed_task OR tr.judge_assignable IS TRUE))"
            )

        where_sql = f"WHERE {' AND '.join(filters)}" if filters else ""

        with self._connection() as conn:
            count_row = conn.execute(
                f"SELECT COUNT(*)::int AS n FROM app.turn_routing tr {where_sql}",
                params,
            ).fetchone()
            assert count_row is not None

            rows = conn.execute(
                f"""
                SELECT
                    tr.id AS routing_id,
                    tr.session_id,
                    tr.turn_index,
                    um.content AS user_content,
                    am.content AS assistant_content,
                    tr.capture_proposed_task,
                    tr.capture_task_title,
                    tr.capture_task_description,
                    tr.judge_assignable,
                    tr.judge_confidence,
                    tr.judge_sentiment,
                    tr.judge_suggested_title,
                    tr.judge_themes,
                    tr.judge_rationale,
                    tr.capture_judge_agreement,
                    tr.user_action,
                    tr.authoritative_decision,
                    tr.user_overrides_judge,
                    tp.id AS proposal_id,
                    tp.status AS proposal_status,
                    t.title AS confirmed_task_title,
                    tr.created_at,
                    tr.updated_at
                FROM app.turn_routing tr
                LEFT JOIN app.messages um ON um.id = tr.user_message_id
                LEFT JOIN app.messages am ON am.id = tr.assistant_message_id
                LEFT JOIN app.task_proposals tp
                    ON tp.session_id = tr.session_id
                   AND tp.message_id = tr.assistant_message_id
                LEFT JOIN app.tasks t ON t.proposal_id = tp.id
                {where_sql}
                ORDER BY tr.created_at DESC
                LIMIT %s OFFSET %s
                """,
                [*params, limit, offset],
            ).fetchall()

        turns: list[ReviewTurnRow] = []
        for row in rows:
            built = _build_review_row(row)
            if assignment_source is not None and built.assignment_source != assignment_source:
                continue
            turns.append(built)

        total = int(count_row["n"])
        if assignment_source is not None:
            total = len(turns)

        return ReviewTurnsPage(turns=turns, total=total, limit=limit, offset=offset)


def _build_review_row(row: dict[str, Any]) -> ReviewTurnRow:
    themes = row["judge_themes"]
    if isinstance(themes, str):
        themes = json.loads(themes)
    confidence = row["judge_confidence"]
    has_task = row["confirmed_task_title"] is not None
    assignment = compute_assignment_source(
        user_action=row["user_action"],
        authoritative_decision=row["authoritative_decision"],
        capture_proposed_task=row["capture_proposed_task"],
        judge_assignable=row["judge_assignable"],
        has_confirmed_task=has_task,
    )
    decision = compute_decision_status(
        user_action=row["user_action"],
        authoritative_decision=row["authoritative_decision"],
        capture_proposed_task=row["capture_proposed_task"],
        judge_assignable=row["judge_assignable"],
    )
    return ReviewTurnRow(
        routing_id=row["routing_id"],
        session_id=row["session_id"],
        turn_index=row["turn_index"],
        user_message_preview=row["user_content"],
        assistant_message_preview=row["assistant_content"],
        capture_proposed_task=row["capture_proposed_task"],
        capture_task_title=row["capture_task_title"],
        capture_task_description=row["capture_task_description"],
        judge_assignable=row["judge_assignable"],
        judge_confidence=float(confidence) if confidence is not None else None,
        judge_sentiment=row["judge_sentiment"],
        judge_suggested_title=row["judge_suggested_title"],
        judge_themes=list(themes or []),
        judge_rationale=row["judge_rationale"],
        capture_judge_agreement=row["capture_judge_agreement"],
        user_action=row["user_action"],
        authoritative_decision=row["authoritative_decision"],
        user_overrides_judge=row["user_overrides_judge"],
        proposal_id=row["proposal_id"],
        proposal_status=row["proposal_status"],
        confirmed_task_title=row["confirmed_task_title"],
        assignment_source=assignment,
        decision_status=decision,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
