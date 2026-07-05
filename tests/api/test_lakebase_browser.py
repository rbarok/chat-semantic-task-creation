"""Lakebase browser API tests."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from api.deps import get_lakebase_browser_repository
from main import app
from repositories.lakebase_browser import BrowsePage, BrowseTableMeta

client = TestClient(app)
LEADERSHIP_HEADERS = {"X-Leadership-User-Id": "dev-user"}


@pytest.fixture(autouse=True)
def browser_env(monkeypatch):
    monkeypatch.setenv("LAKEBASE_BROWSER_ENABLED", "1")
    monkeypatch.setenv("BUNDLE_TARGET", "dev")
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "dev-user")


class FakeBrowserRepo:
    def list_tables(self):
        return [
            BrowseTableMeta(
                key="messages",
                label="Messages",
                classification="internal",
                order_column="created_at",
                columns=("id", "content"),
            )
        ]

    def browse_table(self, table_key: str, *, limit: int = 50, offset: int = 0):
        if table_key != "messages":
            raise KeyError(table_key)
        return BrowsePage(
            table="messages",
            columns=["id", "content"],
            rows=[{"id": str(uuid4()), "content": "hello"}],
            total=1,
            limit=limit,
            offset=offset,
        )


def test_list_tables_disabled_returns_403(monkeypatch):
    monkeypatch.setenv("LAKEBASE_BROWSER_ENABLED", "0")
    response = client.get("/api/lakebase/browse/tables", headers=LEADERSHIP_HEADERS)
    assert response.status_code == 403


def test_list_tables_requires_leadership():
    response = client.get("/api/lakebase/browse/tables")
    assert response.status_code == 401


def test_list_tables_returns_metadata():
    app.dependency_overrides[get_lakebase_browser_repository] = lambda: FakeBrowserRepo()
    try:
        response = client.get("/api/lakebase/browse/tables", headers=LEADERSHIP_HEADERS)
        assert response.status_code == 200
        body = response.json()
        assert body[0]["key"] == "messages"
        assert body[0]["classification"] == "internal"
        assert "redaction_note" in body[0]
    finally:
        app.dependency_overrides.clear()


def test_browse_table_returns_rows():
    app.dependency_overrides[get_lakebase_browser_repository] = lambda: FakeBrowserRepo()
    try:
        response = client.get("/api/lakebase/browse/messages", headers=LEADERSHIP_HEADERS)
        assert response.status_code == 200
        body = response.json()
        assert body["table"] == "messages"
        assert body["columns"] == ["id", "content"]
        assert body["rows"][0]["content"] == "hello"
        assert len(body["rows"][0]["id"]) == 12
        assert "redaction_note" in body
        assert body["total"] == 1
    finally:
        app.dependency_overrides.clear()


def test_browse_unknown_table_returns_404():
    app.dependency_overrides[get_lakebase_browser_repository] = lambda: FakeBrowserRepo()
    try:
        response = client.get("/api/lakebase/browse/not_a_table", headers=LEADERSHIP_HEADERS)
        assert response.status_code == 404
    finally:
        app.dependency_overrides.clear()
