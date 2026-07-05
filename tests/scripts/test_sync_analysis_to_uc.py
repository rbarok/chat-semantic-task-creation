"""Tests for Lakebase → UC conversation_analysis sync (T37)."""

from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "sync_analysis_to_uc.py"
_spec = importlib.util.spec_from_file_location("sync_analysis_to_uc", _SCRIPT)
assert _spec and _spec.loader
sync_mod = importlib.util.module_from_spec(_spec)
import sys as _sys

_sys.modules[_spec.name] = sync_mod
_spec.loader.exec_module(sync_mod)


def test_build_merge_sql_escapes_quotes_and_includes_tags_columns():
    row_id = str(uuid4())
    session_id = str(uuid4())
    created = datetime(2026, 6, 30, 12, 0, 0, tzinfo=timezone.utc)
    synced = datetime(2026, 6, 30, 13, 0, 0, tzinfo=timezone.utc)
    row = {
        "id": row_id,
        "session_id": session_id,
        "user_message_id": None,
        "assistant_message_id": None,
        "user_content": "O'Brien asked for follow-up",
        "assistant_content": "Sure.",
        "is_assignable_task": True,
        "confidence": 0.875,
        "sentiment_polarity": "neutral",
        "themes": ["follow-up"],
        "rationale": "Actionable request.",
        "suggested_title": "Follow up",
        "mlflow_run_id": "run-1",
        "created_at": created,
    }
    sql = sync_mod.build_merge_sql(catalog="dev_llm_chat", row=row, synced_at=synced)
    assert "MERGE INTO dev_llm_chat.analytics.conversation_analysis" in sql
    assert "O''Brien asked for follow-up" in sql
    assert "ARRAY('follow-up')" in sql
    assert "WHEN NOT MATCHED THEN INSERT" in sql
    assert "app.tasks" not in sql.lower()


def test_sync_analysis_to_uc_dry_run(monkeypatch):
    row = {
        "id": str(uuid4()),
        "session_id": str(uuid4()),
        "user_message_id": None,
        "assistant_message_id": None,
        "user_content": "hello",
        "assistant_content": "hi",
        "is_assignable_task": True,
        "confidence": 0.9,
        "sentiment_polarity": "neutral",
        "themes": [],
        "rationale": "test",
        "suggested_title": None,
        "mlflow_run_id": None,
        "created_at": datetime.now(timezone.utc),
    }

    monkeypatch.setattr(sync_mod, "fetch_lakebase_rows", lambda: [row])
    calls: list[str] = []

    class _FakeWorkspace:
        class statement_execution:
            @staticmethod
            def execute_statement(**kwargs):
                calls.append(kwargs["statement"])
                return type("R", (), {"status": type("S", (), {"error": None})()})()

    count = sync_mod.sync_analysis_to_uc(
        catalog="dev_llm_chat",
        warehouse_id="wh-test",
        workspace=_FakeWorkspace(),
        dry_run=True,
    )
    assert count == 1
    assert calls == []
