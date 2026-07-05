"""Session and leadership auth API tests."""

from __future__ import annotations

import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient

from api.leadership_auth import (
    is_leadership_eligible,
    leadership_user_allowlist,
    require_leadership_user,
)
from main import app

client = TestClient(app)


def test_me_returns_dev_user_locally():
    response = client.get("/api/me")
    assert response.status_code == 200
    body = response.json()
    assert body["user_id"]


def test_leadership_allows_forwarded_token_user(monkeypatch):
    monkeypatch.setenv("LEADERSHIP_ALLOW_WORKSPACE_USER", "1")
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "")

    monkeypatch.setattr(
        "api.leadership_auth.resolve_authenticated_viewer",
        lambda _request: "viewer@example.com",
    )

    scope = {
        "type": "http",
        "headers": [(b"x-forwarded-access-token", b"token-value")],
        "method": "GET",
        "path": "/",
    }

    async def receive():
        return {"type": "http.request", "body": b""}

    request = Request(scope, receive)
    assert leadership_user_allowlist(request=request) == frozenset({"viewer@example.com"})
    assert require_leadership_user(request, x_leadership_user_id="dev-user") == "viewer@example.com"


def test_me_leadership_eligible_with_forwarded_token_dev(monkeypatch):
    monkeypatch.setenv("LEADERSHIP_ALLOW_WORKSPACE_USER", "1")
    monkeypatch.setenv("BUNDLE_TARGET", "dev")
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "")

    monkeypatch.setattr(
        "api.session.resolve_viewer_user_id",
        lambda _request: "viewer@example.com",
    )
    monkeypatch.setattr(
        "api.session.is_leadership_eligible",
        lambda _request, user_id: user_id == "viewer@example.com",
    )

    response = client.get(
        "/api/me",
        headers={"x-forwarded-access-token": "token-value"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["user_id"] == "viewer@example.com"
    assert body["leadership_eligible"] is True


def test_leadership_header_denied_when_disabled_on_deployed_app(monkeypatch):
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "dev-user")
    monkeypatch.setenv("LEADERSHIP_ALLOW_HEADER", "0")
    monkeypatch.setenv("DATABRICKS_APP_NAME", "llm-task-chat-dev")
    monkeypatch.setattr("api.leadership_auth.resolve_authenticated_viewer", lambda _request: None)
    monkeypatch.setattr("api.leadership_auth.resolve_workspace_user_name", lambda: None)

    scope = {
        "type": "http",
        "headers": [(b"x-leadership-user-id", b"dev-user")],
        "method": "GET",
        "path": "/",
    }

    async def receive():
        return {"type": "http.request", "body": b""}

    request = Request(scope, receive)
    with pytest.raises(HTTPException) as exc_info:
        require_leadership_user(request, x_leadership_user_id="dev-user")
    assert exc_info.value.status_code == 401


def test_leadership_header_allowed_locally_when_not_configured(monkeypatch):
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "dev-user")
    monkeypatch.delenv("DATABRICKS_APP_NAME", raising=False)
    monkeypatch.delenv("LEADERSHIP_ALLOW_HEADER", raising=False)
    monkeypatch.setattr("api.leadership_auth.resolve_authenticated_viewer", lambda _request: None)
    monkeypatch.setattr("api.leadership_auth.resolve_workspace_user_name", lambda: None)

    scope = {"type": "http", "headers": [], "method": "GET", "path": "/"}

    async def receive():
        return {"type": "http.request", "body": b""}

    request = Request(scope, receive)
    assert require_leadership_user(request, x_leadership_user_id="dev-user") == "dev-user"


def _fake_eval_workspace(monkeypatch):
    class FakeJobs:
        def run_now(self, *, job_id: int):
            from types import SimpleNamespace

            return SimpleNamespace(run_id=123)

    class FakeWorkspace:
        jobs = FakeJobs()

    from services import eval_jobs

    monkeypatch.setattr(eval_jobs, "workspace_client_for_runtime", lambda: FakeWorkspace())


def test_eval_run_judge_allows_forwarded_token(monkeypatch):
    monkeypatch.setenv("EVAL_TRIGGER_ENABLED", "1")
    monkeypatch.setenv("BUNDLE_TARGET", "dev")
    monkeypatch.setenv("LEADERSHIP_ALLOW_WORKSPACE_USER", "1")
    monkeypatch.setenv("JUDGE_WORKER_JOB_ID", "1")

    monkeypatch.setattr(
        "api.leadership_auth.resolve_authenticated_viewer",
        lambda _request: "viewer@example.com",
    )
    monkeypatch.setattr("api.leadership_auth.resolve_workspace_user_name", lambda: None)

    _fake_eval_workspace(monkeypatch)

    response = client.post(
        "/api/eval/run-judge",
        headers={"x-forwarded-access-token": "token-value"},
    )
    assert response.status_code == 200


def test_eval_run_judge_allows_platform_email_header(monkeypatch):
    monkeypatch.setenv("EVAL_TRIGGER_ENABLED", "1")
    monkeypatch.setenv("BUNDLE_TARGET", "dev")
    monkeypatch.setenv("LEADERSHIP_ALLOW_WORKSPACE_USER", "1")
    monkeypatch.setenv("JUDGE_WORKER_JOB_ID", "1")
    monkeypatch.setenv("DATABRICKS_APP_NAME", "llm-task-chat-dev")

    token_calls: list[str] = []

    def _track_token(_request):
        token_calls.append("called")
        return "token-user@example.com"

    monkeypatch.setattr("api.leadership_auth.resolve_user_from_forwarded_token", _track_token)

    _fake_eval_workspace(monkeypatch)

    response = client.post(
        "/api/eval/run-judge",
        headers={
            "x-forwarded-access-token": "token-value",
            "x-forwarded-email": "viewer@example.com",
        },
    )
    assert response.status_code == 200
    assert token_calls == []


def test_eval_run_mlflow_sidecar_allows_forwarded_token(monkeypatch):
    monkeypatch.setenv("EVAL_TRIGGER_ENABLED", "1")
    monkeypatch.setenv("BUNDLE_TARGET", "dev")
    monkeypatch.setenv("LEADERSHIP_ALLOW_WORKSPACE_USER", "1")
    monkeypatch.setenv("MLFLOW_SIDECAR_JOB_ID", "2")

    monkeypatch.setattr(
        "api.leadership_auth.resolve_authenticated_viewer",
        lambda _request: "viewer@example.com",
    )
    monkeypatch.setattr("api.leadership_auth.resolve_workspace_user_name", lambda: None)

    _fake_eval_workspace(monkeypatch)

    response = client.post(
        "/api/eval/run-mlflow-sidecar",
        headers={"x-forwarded-access-token": "token-value"},
    )
    assert response.status_code == 200
    assert response.json()["job_key"] == "mlflow"


def test_eval_job_run_poll_allows_forwarded_token(monkeypatch):
    monkeypatch.setenv("EVAL_TRIGGER_ENABLED", "1")
    monkeypatch.setenv("BUNDLE_TARGET", "dev")
    monkeypatch.setenv("LEADERSHIP_ALLOW_WORKSPACE_USER", "1")

    monkeypatch.setattr(
        "api.leadership_auth.resolve_authenticated_viewer",
        lambda _request: "viewer@example.com",
    )
    monkeypatch.setattr("api.leadership_auth.resolve_workspace_user_name", lambda: None)

    class FakeJobs:
        def get_run(self, *, run_id: int):
            from types import SimpleNamespace

            return SimpleNamespace(
                state=SimpleNamespace(
                    life_cycle_state="TERMINATED",
                    result_state="SUCCESS",
                    state_message="Done",
                )
            )

    class FakeWorkspace:
        jobs = FakeJobs()

    from services import eval_jobs

    monkeypatch.setattr(eval_jobs, "workspace_client_for_runtime", lambda: FakeWorkspace())

    response = client.get(
        "/api/eval/job-runs/99",
        headers={"x-forwarded-access-token": "token-value"},
    )
    assert response.status_code == 200


def test_unresolved_forwarded_token_denied(monkeypatch):
    monkeypatch.setenv("LEADERSHIP_ALLOW_WORKSPACE_USER", "1")
    monkeypatch.setenv("BUNDLE_TARGET", "dev")
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "viewer@example.com")
    monkeypatch.setenv("DATABRICKS_APP_NAME", "llm-task-chat-dev")

    monkeypatch.setattr("api.leadership_auth.resolve_authenticated_viewer", lambda _request: None)
    monkeypatch.setattr("api.leadership_auth.resolve_workspace_user_name", lambda: None)
    monkeypatch.setattr("api.leadership_auth.is_deployed_databricks_app", lambda: True)
    monkeypatch.setattr("api.leadership_auth.is_apps_proxy_request", lambda _request: True)

    scope = {
        "type": "http",
        "headers": [(b"x-forwarded-access-token", b"invalid-token")],
        "method": "GET",
        "path": "/",
    }

    async def receive():
        return {"type": "http.request", "body": b""}

    request = Request(scope, receive)
    assert is_leadership_eligible(request, "unknown") is False

    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        require_leadership_user(request, x_leadership_user_id="dev-user")
    assert exc_info.value.status_code == 401


def test_deployed_app_rejects_client_header_without_token(monkeypatch):
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "dev-user")
    monkeypatch.setenv("DATABRICKS_APP_NAME", "llm-task-chat-dev")
    monkeypatch.setenv("LEADERSHIP_ALLOW_WORKSPACE_USER", "0")

    monkeypatch.setattr("api.leadership_auth.resolve_authenticated_viewer", lambda _request: None)
    monkeypatch.setattr("api.leadership_auth.is_deployed_databricks_app", lambda: True)
    monkeypatch.setattr("api.leadership_auth.is_apps_proxy_request", lambda _request: False)

    scope = {"type": "http", "headers": [], "method": "GET", "path": "/"}

    async def receive():
        return {"type": "http.request", "body": b""}

    request = Request(scope, receive)
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        require_leadership_user(request, x_leadership_user_id="dev-user")
    assert exc_info.value.status_code == 401


def test_deployed_eval_rejects_header_only(monkeypatch):
    monkeypatch.setenv("EVAL_TRIGGER_ENABLED", "1")
    monkeypatch.setenv("BUNDLE_TARGET", "dev")
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "dev-user")
    monkeypatch.setenv("DATABRICKS_APP_NAME", "llm-task-chat-dev")
    monkeypatch.setenv("JUDGE_WORKER_JOB_ID", "1")

    monkeypatch.setattr("api.leadership_auth.resolve_authenticated_viewer", lambda _request: None)
    monkeypatch.setattr("api.leadership_auth.is_deployed_databricks_app", lambda: True)
    monkeypatch.setattr("api.leadership_auth.is_apps_proxy_request", lambda _request: False)

    response = client.post(
        "/api/eval/run-judge",
        headers={"X-Leadership-User-Id": "dev-user"},
    )
    assert response.status_code == 401
