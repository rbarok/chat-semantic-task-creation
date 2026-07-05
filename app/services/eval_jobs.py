"""Trigger Phase 3 async eval jobs from the chat app (dev manual run)."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Literal

from databricks.sdk import WorkspaceClient
from databricks.sdk.errors.platform import PermissionDenied

from repositories.lakebase_connect import workspace_client_for_runtime
from services.dev_features import eval_trigger_enabled

JobKey = Literal["judge", "mlflow"]

_JOB_ID_ENV = {
    "judge": "JUDGE_WORKER_JOB_ID",
    "mlflow": "MLFLOW_SIDECAR_JOB_ID",
}


class EvalJobConfigError(RuntimeError):
    """Eval worker trigger is disabled or misconfigured."""


class EvalJobTriggerError(RuntimeError):
    """Failed to start a bundle job run."""


@dataclass(frozen=True)
class JobRunStarted:
    job_key: JobKey
    job_id: int
    run_id: int


@dataclass(frozen=True)
class JobRunStatus:
    run_id: int
    life_cycle_state: str
    result_state: str | None
    state_message: str | None
    is_terminal: bool
    is_success: bool


def _job_state_str(value: object | None) -> str | None:
    """Normalize SDK enum / string job state to bare name (e.g. TERMINATED)."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    enum_value = getattr(value, "value", None)
    if enum_value is not None:
        return str(enum_value)
    text = str(value)
    if "." in text:
        return text.rsplit(".", 1)[-1]
    return text


def _required_job_id(env_name: str) -> int:
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        raise EvalJobConfigError(f"{env_name} is not configured")
    try:
        return int(raw)
    except ValueError as exc:
        raise EvalJobConfigError(f"{env_name} must be a numeric job id") from exc


def start_eval_job(
    job_key: JobKey,
    *,
    workspace_client: WorkspaceClient | None = None,
) -> JobRunStarted:
    """Start a single bundle job (fire-and-forget)."""
    if not eval_trigger_enabled():
        raise EvalJobConfigError("eval worker trigger is disabled")

    env_name = _JOB_ID_ENV[job_key]
    job_id = _required_job_id(env_name)
    client = workspace_client or workspace_client_for_runtime()

    try:
        run = client.jobs.run_now(job_id=job_id)
    except PermissionDenied as exc:
        raise EvalJobTriggerError(
            f"cannot run {job_key} job — app needs CAN_MANAGE_RUN on the bundle job"
        ) from exc
    except Exception as exc:
        raise EvalJobTriggerError(f"failed to start {job_key} job") from exc

    if run.run_id is None:
        raise EvalJobTriggerError(f"{job_key} job run did not return a run_id")
    return JobRunStarted(job_key=job_key, job_id=job_id, run_id=run.run_id)


def get_job_run_status(
    run_id: int,
    *,
    workspace_client: WorkspaceClient | None = None,
) -> JobRunStatus:
    client = workspace_client or workspace_client_for_runtime()
    run = client.jobs.get_run(run_id=run_id)
    state = run.state
    life_cycle = _job_state_str(state.life_cycle_state if state else None) or "UNKNOWN"
    result = _job_state_str(state.result_state if state else None)
    message = state.state_message if state else None
    terminal = life_cycle in {"TERMINATED", "SKIPPED", "INTERNAL_ERROR"}
    success = life_cycle == "TERMINATED" and result == "SUCCESS"
    return JobRunStatus(
        run_id=run_id,
        life_cycle_state=life_cycle,
        result_state=result,
        state_message=message,
        is_terminal=terminal,
        is_success=success,
    )


def wait_for_job_run(
    run_id: int,
    *,
    timeout_seconds: float = 300.0,
    poll_interval_seconds: float = 3.0,
    workspace_client: WorkspaceClient | None = None,
) -> JobRunStatus:
    deadline = time.monotonic() + timeout_seconds
    while True:
        status = get_job_run_status(run_id, workspace_client=workspace_client)
        if status.is_terminal:
            return status
        if time.monotonic() >= deadline:
            raise EvalJobTriggerError(f"job run {run_id} did not finish within {timeout_seconds:.0f}s")
        time.sleep(poll_interval_seconds)
