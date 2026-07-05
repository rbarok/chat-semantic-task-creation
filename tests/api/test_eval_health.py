"""Eval health API tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from main import app
from services.eval_health import EvalHealthSnapshot

client = TestClient(app)
LEADERSHIP_HEADERS = {"X-Leadership-User-Id": "dev-user"}


@pytest.fixture(autouse=True)
def health_env(monkeypatch):
    monkeypatch.setenv("EVAL_HEALTH_ENABLED", "1")
    monkeypatch.setenv("BUNDLE_TARGET", "dev")
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "dev-user")


def test_eval_health_disabled_returns_403(monkeypatch):
    monkeypatch.setenv("EVAL_HEALTH_ENABLED", "0")
    response = client.get("/api/eval/health", headers=LEADERSHIP_HEADERS)
    assert response.status_code == 403


def test_eval_health_requires_leadership():
    response = client.get("/api/eval/health")
    assert response.status_code == 401


def test_eval_health_returns_aggregates(monkeypatch):
    snapshot = EvalHealthSnapshot(
        queue_pending_judge=2,
        queue_pending_mlflow=1,
        queue_done=10,
        queue_failed=0,
        routing_pending=8,
        routing_user=3,
        assignment_awaiting_user=4,
        assignment_judge_flagged_only=2,
        assignment_user_confirmed=1,
        mlflow_turn_runs_sampled=5,
        mlflow_required_param_coverage_pct=92.5,
        mlflow_optional_missing_count=3,
    )
    monkeypatch.setattr("api.eval_health.fetch_eval_health", lambda: snapshot)

    response = client.get("/api/eval/health", headers=LEADERSHIP_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["queue_pending_judge"] == 2
    assert body["routing_pending"] == 8
    assert body["mlflow_required_param_coverage_pct"] == 92.5
    assert "experiment" not in body
    assert "url" not in str(body).lower()
