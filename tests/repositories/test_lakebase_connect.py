"""Lakebase OAuth connection factory tests — no live credentials or token output."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from repositories import lakebase_connect


@pytest.fixture(autouse=True)
def _clear_caches():
    lakebase_connect._token_cache._token = None
    lakebase_connect._token_cache._expire_at = None
    lakebase_connect._host_cache.clear()
    lakebase_connect._runtime_client = None
    yield
    lakebase_connect._token_cache._token = None
    lakebase_connect._token_cache._expire_at = None
    lakebase_connect._host_cache.clear()
    lakebase_connect._runtime_client = None


def test_resolve_endpoint_from_branch_id(monkeypatch):
    monkeypatch.delenv("LAKEBASE_ENDPOINT", raising=False)
    monkeypatch.setenv("LAKEBASE_BRANCH_ID", "projects/demo/branches/production")
    assert lakebase_connect.resolve_lakebase_endpoint() == (
        "projects/demo/branches/production/endpoints/primary"
    )


def test_parses_string_expire_time(monkeypatch):
    monkeypatch.setenv("LAKEBASE_ENDPOINT", "projects/demo/branches/production/endpoints/primary")
    monkeypatch.setenv("LAKEBASE_PG_USER", "user@example.com")

    workspace = MagicMock()
    workspace.postgres.get_endpoint.return_value = SimpleNamespace(
        status=SimpleNamespace(hosts=SimpleNamespace(host="db.example.com"))
    )
    workspace.postgres.generate_database_credential.return_value = SimpleNamespace(
        token="secret-token",
        expire_time="2099-01-01T00:00:00Z",
    )

    connect = lakebase_connect.lakebase_oauth_connection_factory(
        workspace_client=workspace,
        endpoint="projects/demo/branches/production/endpoints/primary",
    )

    captured: dict[str, object] = {}

    def fake_connect(**kwargs):
        captured.update(kwargs)
        return MagicMock()

    monkeypatch.setattr(lakebase_connect.psycopg, "connect", fake_connect)
    connect()
    assert captured["password"] == "secret-token"


def test_oauth_factory_uses_sdk_without_logging_token(monkeypatch):
    monkeypatch.setenv("LAKEBASE_ENDPOINT", "projects/demo/branches/production/endpoints/primary")
    monkeypatch.setenv("LAKEBASE_PG_USER", "user@example.com")

    workspace = MagicMock()
    workspace.postgres.get_endpoint.return_value = SimpleNamespace(
        status=SimpleNamespace(hosts=SimpleNamespace(host="db.example.com"))
    )
    workspace.postgres.generate_database_credential.return_value = SimpleNamespace(
        token="secret-token",
        expire_time=datetime(2099, 1, 1, tzinfo=timezone.utc),
    )

    connect = lakebase_connect.lakebase_oauth_connection_factory(
        workspace_client=workspace,
        endpoint="projects/demo/branches/production/endpoints/primary",
    )

    captured: dict[str, object] = {}

    def fake_connect(**kwargs):
        captured.update(kwargs)
        return MagicMock()

    monkeypatch.setattr(lakebase_connect.psycopg, "connect", fake_connect)
    connect()

    assert captured["host"] == "db.example.com"
    assert captured["user"] == "user@example.com"
    assert captured["password"] == "secret-token"
    assert captured["sslmode"] == "require"
    workspace.postgres.generate_database_credential.assert_called_once()


def test_runtime_workspace_client_prefers_service_principal(monkeypatch):
    monkeypatch.setenv("DATABRICKS_CLIENT_ID", "app-client-id")
    monkeypatch.delenv("DATABRICKS_CONFIG_PROFILE", raising=False)

    captured: dict[str, object] = {}

    def fake_workspace_client(**kwargs):
        captured.update(kwargs)
        return MagicMock()

    monkeypatch.setattr(lakebase_connect, "WorkspaceClient", fake_workspace_client)
    lakebase_connect.workspace_client_for_runtime()
    assert captured == {}


def test_connect_applies_session_role(monkeypatch):
    monkeypatch.setenv("LAKEBASE_ENDPOINT", "projects/demo/branches/production/endpoints/primary")
    monkeypatch.setenv("LAKEBASE_PG_USER", "user@example.com")
    monkeypatch.setenv("LAKEBASE_PG_ROLE", "llm_task_chat_app")

    workspace = MagicMock()
    workspace.postgres.get_endpoint.return_value = SimpleNamespace(
        status=SimpleNamespace(hosts=SimpleNamespace(host="db.example.com"))
    )
    workspace.postgres.generate_database_credential.return_value = SimpleNamespace(
        token="secret-token",
        expire_time=datetime(2099, 1, 1, tzinfo=timezone.utc),
    )

    connect = lakebase_connect.lakebase_oauth_connection_factory(
        workspace_client=workspace,
        endpoint="projects/demo/branches/production/endpoints/primary",
    )

    mock_conn = MagicMock()

    def fake_connect(**kwargs):
        return mock_conn

    monkeypatch.setattr(lakebase_connect.psycopg, "connect", fake_connect)
    connect()
    mock_conn.execute.assert_called_once()
