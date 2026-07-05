"""Browse redaction helper tests."""

from __future__ import annotations

from uuid import uuid4

from services.api_redaction import redact_browse_page
from services.session_ref import opaque_ref


def test_redact_browse_page_drops_blocked_columns():
    row_id = uuid4()
    columns, rows = redact_browse_page(
        ["id", "mlflow_run_id", "content"],
        [{"id": str(row_id), "mlflow_run_id": "run-secret", "content": "hello world"}],
    )
    assert "mlflow_run_id" not in columns
    assert rows[0]["id"] == opaque_ref(row_id)
    assert rows[0]["content"] == "hello world"


def test_redact_browse_page_truncates_long_content():
    long_text = "x" * 300
    _columns, rows = redact_browse_page(["content"], [{"content": long_text}])
    assert len(rows[0]["content"]) <= 200
