"""Read-only allowlisted Lakebase table browser for dev ops UI."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterator
from uuid import UUID

import psycopg
from psycopg import sql

from repositories.lakebase_connect import ConnectionFactory, default_connection_factory

MAX_CELL_LEN = 400
DEFAULT_LIMIT = 50
MAX_LIMIT = 200

REDACTION_NOTE = (
    "Leadership dev browser: explicit column allowlist, opaque ID refs, "
    "truncated text — no mlflow_run_id or raw message dumps."
)


@dataclass(frozen=True)
class BrowseTableMeta:
    key: str
    label: str
    classification: str
    order_column: str
    columns: tuple[str, ...]


@dataclass(frozen=True)
class BrowsePage:
    table: str
    columns: list[str]
    rows: list[dict[str, Any]]
    total: int
    limit: int
    offset: int
    redaction_note: str = REDACTION_NOTE


BROWSE_TABLES: dict[str, BrowseTableMeta] = {
    "chat_sessions": BrowseTableMeta(
        key="chat_sessions",
        label="Chat sessions",
        classification="internal",
        order_column="updated_at",
        columns=("id", "user_id", "title", "created_at", "updated_at"),
    ),
    "messages": BrowseTableMeta(
        key="messages",
        label="Messages",
        classification="internal",
        order_column="created_at",
        columns=("id", "session_id", "role", "content", "created_at"),
    ),
    "task_proposals": BrowseTableMeta(
        key="task_proposals",
        label="Task proposals",
        classification="confidential",
        order_column="created_at",
        columns=("id", "session_id", "message_id", "title", "status", "created_at", "updated_at"),
    ),
    "tasks": BrowseTableMeta(
        key="tasks",
        label="Tasks",
        classification="confidential",
        order_column="updated_at",
        columns=(
            "id",
            "proposal_id",
            "user_id",
            "title",
            "status",
            "confirmed_at",
            "created_at",
            "updated_at",
        ),
    ),
    "conversation_analysis": BrowseTableMeta(
        key="conversation_analysis",
        label="Conversation analysis",
        classification="confidential",
        order_column="created_at",
        columns=(
            "id",
            "session_id",
            "is_assignable_task",
            "confidence",
            "sentiment_polarity",
            "themes",
            "suggested_title",
            "created_at",
        ),
    ),
    "turn_eval_queue": BrowseTableMeta(
        key="turn_eval_queue",
        label="Turn eval queue",
        classification="internal",
        order_column="created_at",
        columns=(
            "id",
            "session_id",
            "turn_index",
            "status",
            "capture_proposed_task",
            "capture_task_title",
            "judge_routing",
            "retry_count",
            "created_at",
            "updated_at",
        ),
    ),
    "turn_routing": BrowseTableMeta(
        key="turn_routing",
        label="Turn routing",
        classification="confidential",
        order_column="created_at",
        columns=(
            "id",
            "session_id",
            "turn_index",
            "capture_proposed_task",
            "capture_task_title",
            "judge_assignable",
            "judge_confidence",
            "judge_sentiment",
            "judge_themes",
            "user_action",
            "authoritative_decision",
            "created_at",
        ),
    ),
    "turn_eval_events": BrowseTableMeta(
        key="turn_eval_events",
        label="Turn eval events",
        classification="confidential",
        order_column="created_at",
        columns=(
            "id",
            "event_type",
            "status",
            "session_id",
            "task_id",
            "proposal_id",
            "user_action",
            "created_at",
            "updated_at",
        ),
    ),
    "pulse_timeseries": BrowseTableMeta(
        key="pulse_timeseries",
        label="Pulse timeseries",
        classification="internal",
        order_column="bucket_start",
        columns=(
            "session_id",
            "bucket_start",
            "bucket_end",
            "velocity_index",
            "tension_index",
            "frustration",
            "fear",
            "confidence",
            "queue_pressure",
            "temperature",
            "message_count",
            "turn_count",
            "created_at",
        ),
    ),
    "pulse_events": BrowseTableMeta(
        key="pulse_events",
        label="Pulse events",
        classification="internal",
        order_column="event_at",
        columns=(
            "session_id",
            "event_at",
            "event_type",
            "summary",
            "dimension",
            "delta",
            "suggestion_kind",
            "bucket_start",
        ),
    ),
    "semantic_currents": BrowseTableMeta(
        key="semantic_currents",
        label="Semantic currents",
        classification="internal",
        order_column="last_seen_at",
        columns=("session_id", "title", "summary", "concept_tags", "status", "turn_count", "last_seen_at"),
    ),
}


def _serialize_cell(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (dict, list)):
        text = str(value)
        if len(text) > MAX_CELL_LEN:
            return text[: MAX_CELL_LEN - 1] + "…"
        return value
    text = str(value)
    if len(text) > MAX_CELL_LEN:
        return text[: MAX_CELL_LEN - 1] + "…"
    return text


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    return {key: _serialize_cell(value) for key, value in row.items()}


class LakebaseBrowserRepository:
    """Parameterized SELECT-only access to allowlisted app.* tables."""

    def __init__(self, connection_factory: ConnectionFactory | None = None) -> None:
        self._connection_factory = connection_factory or default_connection_factory()

    @contextmanager
    def _connection(self) -> Iterator[psycopg.Connection]:
        conn = self._connection_factory()
        try:
            yield conn
        finally:
            conn.close()

    def list_tables(self) -> list[BrowseTableMeta]:
        return list(BROWSE_TABLES.values())

    def browse_table(self, table_key: str, *, limit: int = DEFAULT_LIMIT, offset: int = 0) -> BrowsePage:
        meta = BROWSE_TABLES.get(table_key)
        if meta is None:
            raise KeyError(table_key)

        safe_limit = max(1, min(limit, MAX_LIMIT))
        safe_offset = max(0, offset)
        order_col = meta.order_column
        column_sql = sql.SQL(", ").join(sql.Identifier(column) for column in meta.columns)

        with self._connection() as conn:
            count_row = conn.execute(
                sql.SQL("SELECT COUNT(*) AS total FROM {}").format(
                    sql.Identifier("app", meta.key)
                )
            ).fetchone()
            total = int(count_row["total"]) if count_row else 0

            rows = conn.execute(
                sql.SQL(
                    "SELECT {} FROM {} ORDER BY {} DESC NULLS LAST LIMIT %s OFFSET %s"
                ).format(
                    column_sql,
                    sql.Identifier("app", meta.key),
                    sql.Identifier(order_col),
                ),
                (safe_limit, safe_offset),
            ).fetchall()

        serialized = [_serialize_row(dict(row)) for row in rows]
        columns = list(meta.columns)

        return BrowsePage(
            table=table_key,
            columns=columns,
            rows=serialized,
            total=total,
            limit=safe_limit,
            offset=safe_offset,
        )
