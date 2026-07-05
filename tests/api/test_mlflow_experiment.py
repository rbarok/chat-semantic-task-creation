"""MLflow experiment browser API tests."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from main import app
from services import mlflow_experiment_browser as browser

client = TestClient(app)
LEADERSHIP_HEADERS = {"X-Leadership-User-Id": "dev-user"}


@pytest.fixture(autouse=True)
def browser_env(monkeypatch):
    monkeypatch.setenv("MLFLOW_BROWSER_ENABLED", "1")
    monkeypatch.setenv("BUNDLE_TARGET", "dev")
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "dev-user")


def test_experiment_disabled_returns_403(monkeypatch):
    monkeypatch.setenv("MLFLOW_BROWSER_ENABLED", "0")
    response = client.get("/api/mlflow/experiment", headers=LEADERSHIP_HEADERS)
    assert response.status_code == 403


def test_experiment_requires_leadership():
    response = client.get("/api/mlflow/experiment")
    assert response.status_code == 401


def test_experiment_returns_dashboard(monkeypatch):
    dashboard = browser.ExperimentDashboard(
        experiment_id="exp-1",
        experiment_name="/Shared/llm_task_chat_eval",
        workspace_experiment_url="https://dbc.example.com/ml/experiments/exp-1",
        run_count=1,
        finished_count=1,
        failed_count=0,
        avg_capture_latency_ms=120.5,
        runs=[
            browser.ExperimentRunRow(
                run_id="run-1",
                run_name="llm_turn_abc_1",
                status="FINISHED",
                start_time_ms=1_700_000_000_000,
                user_request_preview="Add a task for deploy",
                assistant_response_preview="I can help with that.",
                judge_routing="route_conversation_analysis",
                capture_latency_ms=120.0,
                judge_latency_ms=450.0,
                judge_assignable=True,
                workspace_run_url="https://dbc.example.com/ml/experiments/exp-1/runs/run-1",
            )
        ],
    )
    monkeypatch.setattr(
        "api.mlflow_experiment.fetch_experiment_dashboard",
        lambda **kwargs: dashboard,
    )

    response = client.get("/api/mlflow/experiment", headers=LEADERSHIP_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["experiment_name"] == "/Shared/llm_task_chat_eval"
    assert body["run_count"] == 1
    assert body["runs"][0]["user_request_preview"] == "Add a task for deploy"
    assert body["runs"][0]["judge_assignable"] is True
    assert "experiment_id" not in body
    assert "workspace" not in str(body).lower()


def test_parse_run_extracts_params_and_metrics():
    run = SimpleNamespace(
        info=SimpleNamespace(
            run_id="run-99",
            run_name="llm_turn_session_2",
            status="FINISHED",
            start_time=1_700_000_000_000,
        ),
        data=SimpleNamespace(
            params={
                "user_request": "hello",
                "assistant_response": "hi there",
                "judge_routing": "route_none",
                "judge_assignable": "false",
            },
            metrics={"llm.capture_latency_ms": 88.0, "llm.judge_latency_ms": 200.0},
            tags={"llm.judge.routing": "route_none"},
        ),
    )
    row = browser._parse_run(
        run,
        host="https://dbc.example.com",
        experiment_id="exp-1",
    )
    assert row.run_id == "run-99"
    assert row.capture_latency_ms == 88.0
    assert row.judge_assignable is False
    assert row.workspace_run_url == "https://dbc.example.com/ml/experiments/exp-1/runs/run-99"
