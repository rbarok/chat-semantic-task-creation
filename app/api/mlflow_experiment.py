"""Dev-only read-only MLflow GenAI experiment dashboard API."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from api.leadership_auth import require_leadership_user
from services.mlflow_experiment_browser import (
    DEFAULT_RUN_LIMIT,
    fetch_experiment_dashboard,
    mlflow_browser_enabled,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/mlflow", tags=["mlflow-browser"])


class ExperimentRunOut(BaseModel):
    run_name: str
    status: str
    start_time_ms: int | None
    user_request_preview: str | None
    assistant_response_preview: str | None
    judge_routing: str | None
    capture_latency_ms: float | None
    judge_latency_ms: float | None
    judge_assignable: bool | None


class ExperimentDashboardOut(BaseModel):
    experiment_name: str
    run_count: int
    finished_count: int
    failed_count: int
    avg_capture_latency_ms: float | None
    runs: list[ExperimentRunOut]


def _ensure_browser_enabled() -> None:
    if not mlflow_browser_enabled():
        raise HTTPException(status_code=403, detail="mlflow browser is disabled")


@router.get("/experiment", response_model=ExperimentDashboardOut)
def get_experiment_dashboard(
    _user: Annotated[str, Depends(require_leadership_user)],
    limit: Annotated[int, Query(ge=1, le=200)] = DEFAULT_RUN_LIMIT,
) -> ExperimentDashboardOut:
    _ensure_browser_enabled()
    try:
        dashboard = fetch_experiment_dashboard(limit=limit)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("mlflow experiment fetch failed", exc_info=True)
        raise HTTPException(status_code=502, detail="failed to load experiment") from exc

    return ExperimentDashboardOut(
        experiment_name=dashboard.experiment_name,
        run_count=dashboard.run_count,
        finished_count=dashboard.finished_count,
        failed_count=dashboard.failed_count,
        avg_capture_latency_ms=dashboard.avg_capture_latency_ms,
        runs=[
            ExperimentRunOut(
                run_name=row.run_name,
                status=row.status,
                start_time_ms=row.start_time_ms,
                user_request_preview=row.user_request_preview,
                assistant_response_preview=row.assistant_response_preview,
                judge_routing=row.judge_routing,
                capture_latency_ms=row.capture_latency_ms,
                judge_latency_ms=row.judge_latency_ms,
                judge_assignable=row.judge_assignable,
            )
            for row in dashboard.runs
        ],
    )
