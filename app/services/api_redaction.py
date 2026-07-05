"""Leadership API redaction helpers — aggregates and opaque refs only."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from services.session_ref import opaque_ref

LEADERSHIP_PREVIEW_MAX = 200
BROWSE_CONTENT_MAX = 200

_BLOCKED_BROWSE_COLUMNS = frozenset(
    {
        "mlflow_run_id",
        "payload",
        "user_content",
        "assistant_content",
        "error_message",
        "capture_endpoint",
        "judge_endpoint",
    }
)

_TRUNCATE_BROWSE_COLUMNS = frozenset(
    {
        "content",
        "description",
        "capture_task_description",
        "judge_rationale",
        "summary",
        "rationale",
        "title",
        "capture_task_title",
        "judge_suggested_title",
        "suggested_title",
    }
)

_UUID_COLUMN_NAMES = frozenset({"id"})


def truncate_preview(text: str | None, *, limit: int = LEADERSHIP_PREVIEW_MAX) -> str | None:
    if text is None:
        return None
    cleaned = text.strip()
    if not cleaned:
        return None
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1] + "…"


def redact_browse_cell(column: str, value: Any) -> Any:
    """Redact UUID/id columns and truncate sensitive text in Lakebase browser rows."""
    col = column.lower()
    if col in _BLOCKED_BROWSE_COLUMNS:
        return None
    if value is None:
        return None
    if isinstance(value, UUID):
        return opaque_ref(value)
    if col in _UUID_COLUMN_NAMES or col.endswith("_id"):
        text = str(value).strip()
        try:
            parsed = UUID(text)
            return opaque_ref(parsed)
        except ValueError:
            if len(text) > BROWSE_CONTENT_MAX:
                return text[: BROWSE_CONTENT_MAX - 1] + "…"
            return text
    if col in _TRUNCATE_BROWSE_COLUMNS and isinstance(value, str) and len(value) > BROWSE_CONTENT_MAX:
        return value[: BROWSE_CONTENT_MAX - 1] + "…"
    return value


def redact_browse_page(columns: list[str], rows: list[dict[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    """Drop blocked columns and redact cell values for leadership browser responses."""
    visible_columns = [column for column in columns if column.lower() not in _BLOCKED_BROWSE_COLUMNS]
    redacted_rows = [
        {column: redact_browse_cell(column, row.get(column)) for column in visible_columns}
        for row in rows
    ]
    return visible_columns, redacted_rows
