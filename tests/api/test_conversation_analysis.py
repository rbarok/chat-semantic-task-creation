"""Leadership conversation analysis API tests."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from api.deps import get_conversation_analysis_repository
from api.leadership_auth import leadership_user_allowlist
from main import app
from repositories.conversation_analysis import (
    ConversationAnalysisRepository,
    ConversationAnalysisRow,
)


def _row(*, title: str = "Follow up") -> ConversationAnalysisRow:
    now = datetime.now(timezone.utc)
    return ConversationAnalysisRow(
        id=uuid4(),
        session_id=uuid4(),
        user_message_id=uuid4(),
        assistant_message_id=uuid4(),
        user_content="Remind me to call",
        assistant_content="Sure.",
        is_assignable_task=True,
        confidence=0.9,
        sentiment_polarity="neutral",
        themes=["follow-up"],
        rationale="Actionable.",
        suggested_title=title,
        mlflow_run_id="run-1",
        created_at=now,
    )


class FakeConversationAnalysisRepository(ConversationAnalysisRepository):
    def __init__(self, rows: list[ConversationAnalysisRow]) -> None:
        self._rows = rows

    def list_flagged_turns(self, *, limit: int = 50, offset: int = 0):
        page = self._rows[offset : offset + limit]
        return page, len(self._rows)


@pytest.fixture
def leadership_env(monkeypatch):
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "leader-1,leader-2")


@pytest.fixture
def client(leadership_env):
    rows = [_row(title="First"), _row(title="Second")]
    app.dependency_overrides[get_conversation_analysis_repository] = lambda: (
        FakeConversationAnalysisRepository(rows)
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_list_requires_leadership_header(client):
    response = client.get("/api/conversation-analysis")
    assert response.status_code == 401


def test_list_rejects_non_allowlisted_user(client):
    response = client.get(
        "/api/conversation-analysis",
        headers={"X-Leadership-User-Id": "not-a-leader"},
    )
    assert response.status_code == 403


def test_list_returns_paginated_rows(client):
    response = client.get(
        "/api/conversation-analysis",
        headers={"X-Leadership-User-Id": "leader-1"},
        params={"limit": 1, "offset": 0},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["limit"] == 1
    assert body["offset"] == 0
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["is_assignable_task"] is True
    assert item["suggested_title"] == "First"
    assert len(item["analysis_ref"]) == 12
    assert len(item["session_ref"]) == 12
    assert "id" not in item
    assert "session_id" not in item
    assert "mlflow_run_id" not in item
    assert "user_content" not in item


def test_list_rejects_when_allowlist_unconfigured(monkeypatch):
    monkeypatch.delenv("LEADERSHIP_USER_IDS", raising=False)
    monkeypatch.delenv("LEADERSHIP_ALLOW_WORKSPACE_USER", raising=False)
    app.dependency_overrides[get_conversation_analysis_repository] = lambda: (
        FakeConversationAnalysisRepository([])
    )
    client = TestClient(app)
    response = client.get(
        "/api/conversation-analysis",
        headers={"X-Leadership-User-Id": "leader-1"},
    )
    app.dependency_overrides.clear()
    assert response.status_code == 503


def test_leadership_api_has_no_mutations():
    import inspect

    from api import conversation_analysis as mod

    source = inspect.getsource(mod)
    lowered = source.lower()
    assert "insert into" not in lowered
    assert "update " not in lowered
    assert "delete from" not in lowered


def test_allowlist_parses_csv(monkeypatch):
    monkeypatch.setenv("LEADERSHIP_USER_IDS", " a@example.com , b@example.com ")
    monkeypatch.delenv("LEADERSHIP_ALLOW_WORKSPACE_USER", raising=False)
    assert leadership_user_allowlist() == frozenset({"a@example.com", "b@example.com"})


def test_allowlist_includes_workspace_user_when_enabled(monkeypatch):
    monkeypatch.delenv("LEADERSHIP_USER_IDS", raising=False)
    monkeypatch.setenv("LEADERSHIP_ALLOW_WORKSPACE_USER", "1")
    monkeypatch.setattr(
        "api.leadership_auth.resolve_workspace_user_name",
        lambda: "workspace-user@example.com",
    )
    assert leadership_user_allowlist() == frozenset({"workspace-user@example.com"})
