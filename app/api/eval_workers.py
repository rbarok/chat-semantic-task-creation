"""Dev-only API to manually trigger Phase 3 eval bundle jobs."""

from __future__ import annotations

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.leadership_auth import require_leadership_user
from services.eval_jobs import (
    EvalJobConfigError,
    EvalJobTriggerError,
    JobRunStarted,
    JobRunStatus,
    eval_trigger_enabled,
    get_job_run_status,
    start_eval_job,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/eval", tags=["eval"])


class JobRunOut(BaseModel):
    job_key: Literal["judge", "mlflow"]
    run_id: int


class JobRunStatusOut(BaseModel):
    run_id: int
    life_cycle_state: str
    result_state: str | None
    state_message: str | None
    is_terminal: bool
    is_success: bool


def _ensure_eval_enabled() -> None:
    if not eval_trigger_enabled():
        raise HTTPException(status_code=403, detail="eval worker trigger is disabled")


def _handle_eval_errors(exc: Exception) -> HTTPException:
    if isinstance(exc, EvalJobConfigError):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, EvalJobTriggerError):
        return HTTPException(status_code=502, detail=str(exc))
    return HTTPException(status_code=500, detail="eval worker trigger failed")


@router.post("/run-judge", response_model=JobRunOut)
def post_run_judge(
    leadership_user: Annotated[str, Depends(require_leadership_user)],
) -> JobRunOut:
    _ensure_eval_enabled()
    try:
        started = start_eval_job("judge")
    except (EvalJobConfigError, EvalJobTriggerError) as exc:
        raise _handle_eval_errors(exc) from exc

    logger.info("judge worker triggered by=%s run_id=%s", leadership_user, started.run_id)
    return JobRunOut(job_key="judge", run_id=started.run_id)


@router.post("/run-mlflow-sidecar", response_model=JobRunOut)
def post_run_mlflow_sidecar(
    leadership_user: Annotated[str, Depends(require_leadership_user)],
) -> JobRunOut:
    _ensure_eval_enabled()
    try:
        started = start_eval_job("mlflow")
    except (EvalJobConfigError, EvalJobTriggerError) as exc:
        raise _handle_eval_errors(exc) from exc

    logger.info("mlflow sidecar triggered by=%s run_id=%s", leadership_user, started.run_id)
    return JobRunOut(job_key="mlflow", run_id=started.run_id)


@router.get("/job-runs/{run_id}", response_model=JobRunStatusOut)
def get_eval_job_run(
    run_id: int,
    _leadership_user: Annotated[str, Depends(require_leadership_user)],
) -> JobRunStatusOut:
    _ensure_eval_enabled()
    try:
        status = get_job_run_status(run_id)
    except Exception as exc:
        logger.warning("job run status fetch failed run_id=%s", run_id, exc_info=True)
        raise HTTPException(status_code=502, detail="failed to fetch job run status") from exc

    return JobRunStatusOut(
        run_id=status.run_id,
        life_cycle_state=status.life_cycle_state,
        result_state=status.result_state,
        state_message=status.state_message,
        is_terminal=status.is_terminal,
        is_success=status.is_success,
    )
