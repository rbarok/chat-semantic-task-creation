"""Eval worker trigger API tests."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from services import eval_jobs
from main import app

client = TestClient(app)
LEADERSHIP_HEADERS = {"X-Leadership-User-Id": "dev-user"}
FAKE_JUDGE_JOB_ID = 100000000000001
FAKE_MLFLOW_JOB_ID = 100000000000002


@pytest.fixture(autouse=True)
def enable_eval_trigger(monkeypatch):
    monkeypatch.setenv("EVAL_TRIGGER_ENABLED", "1")
    monkeypatch.setenv("BUNDLE_TARGET", "dev")
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "dev-user")
    monkeypatch.setenv("JUDGE_WORKER_JOB_ID", str(FAKE_JUDGE_JOB_ID))
    monkeypatch.setenv("MLFLOW_SIDECAR_JOB_ID", str(FAKE_MLFLOW_JOB_ID))


def test_run_judge_disabled_returns_403(monkeypatch):
    monkeypatch.setenv("EVAL_TRIGGER_ENABLED", "0")
    response = client.post("/api/eval/run-judge", headers=LEADERSHIP_HEADERS)
    assert response.status_code == 403


def test_run_judge_requires_leadership_header():
    response = client.post("/api/eval/run-judge")
    assert response.status_code == 401


def test_run_judge_starts_job(monkeypatch):
    class FakeJobs:
        def run_now(self, *, job_id: int):
            assert job_id == FAKE_JUDGE_JOB_ID
            return SimpleNamespace(run_id=9001)

    class FakeWorkspace:
        jobs = FakeJobs()

    monkeypatch.setattr(eval_jobs, "workspace_client_for_runtime", lambda: FakeWorkspace())

    response = client.post("/api/eval/run-judge", headers=LEADERSHIP_HEADERS)
    assert response.status_code == 200
    assert response.json() == {"job_key": "judge", "run_id": 9001}


def test_run_mlflow_sidecar_starts_job(monkeypatch):
    class FakeJobs:
        def run_now(self, *, job_id: int):
            assert job_id == FAKE_MLFLOW_JOB_ID
            return SimpleNamespace(run_id=9002)

    class FakeWorkspace:
        jobs = FakeJobs()

    monkeypatch.setattr(eval_jobs, "workspace_client_for_runtime", lambda: FakeWorkspace())

    response = client.post("/api/eval/run-mlflow-sidecar", headers=LEADERSHIP_HEADERS)
    assert response.status_code == 200
    assert response.json() == {"job_key": "mlflow", "run_id": 9002}


def test_get_job_run_status(monkeypatch):
    class FakeJobs:
        def get_run(self, *, run_id: int):
            assert run_id == 42
            return SimpleNamespace(
                state=SimpleNamespace(
                    life_cycle_state="TERMINATED",
                    result_state="SUCCESS",
                    state_message="Done",
                )
            )

    class FakeWorkspace:
        jobs = FakeJobs()

    monkeypatch.setattr(eval_jobs, "workspace_client_for_runtime", lambda: FakeWorkspace())

    response = client.get("/api/eval/job-runs/42", headers=LEADERSHIP_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["is_terminal"] is True
    assert body["is_success"] is True
