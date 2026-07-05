"""Unit tests for eval job status parsing."""

from __future__ import annotations

from types import SimpleNamespace

from databricks.sdk.service.jobs import RunLifeCycleState, RunResultState

from services import eval_jobs


def test_get_job_run_status_with_sdk_enums(monkeypatch):
    class FakeJobs:
        def get_run(self, *, run_id: int):
            assert run_id == 99
            return SimpleNamespace(
                state=SimpleNamespace(
                    life_cycle_state=RunLifeCycleState.TERMINATED,
                    result_state=RunResultState.SUCCESS,
                    state_message="Done",
                )
            )

    class FakeWorkspace:
        jobs = FakeJobs()

    monkeypatch.setattr(eval_jobs, "workspace_client_for_runtime", lambda: FakeWorkspace())

    status = eval_jobs.get_job_run_status(99)
    assert status.life_cycle_state == "TERMINATED"
    assert status.result_state == "SUCCESS"
    assert status.is_terminal is True
    assert status.is_success is True


def test_get_job_run_status_running_not_terminal(monkeypatch):
    class FakeJobs:
        def get_run(self, *, run_id: int):
            return SimpleNamespace(
                state=SimpleNamespace(
                    life_cycle_state=RunLifeCycleState.RUNNING,
                    result_state=None,
                    state_message=None,
                )
            )

    class FakeWorkspace:
        jobs = FakeJobs()

    monkeypatch.setattr(eval_jobs, "workspace_client_for_runtime", lambda: FakeWorkspace())

    status = eval_jobs.get_job_run_status(1)
    assert status.life_cycle_state == "RUNNING"
    assert status.is_terminal is False
    assert status.is_success is False
