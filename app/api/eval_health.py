"""Dev-only eval pipeline health aggregates — leadership-gated."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.leadership_auth import require_leadership_user
from services.eval_health import EvalHealthSnapshot, eval_health_enabled, fetch_eval_health

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/eval", tags=["eval-health"])


class EvalHealthOut(BaseModel):
    queue_pending_judge: int
    queue_pending_mlflow: int
    queue_done: int
    queue_failed: int
    routing_pending: int
    routing_user: int
    assignment_awaiting_user: int
    assignment_judge_flagged_only: int
    assignment_user_confirmed: int
    mlflow_turn_runs_sampled: int
    mlflow_required_param_coverage_pct: float | None
    mlflow_optional_missing_count: int


def _ensure_enabled() -> None:
    if not eval_health_enabled():
        raise HTTPException(status_code=403, detail="eval health is disabled")


def _to_out(snapshot: EvalHealthSnapshot) -> EvalHealthOut:
    return EvalHealthOut(
        queue_pending_judge=snapshot.queue_pending_judge,
        queue_pending_mlflow=snapshot.queue_pending_mlflow,
        queue_done=snapshot.queue_done,
        queue_failed=snapshot.queue_failed,
        routing_pending=snapshot.routing_pending,
        routing_user=snapshot.routing_user,
        assignment_awaiting_user=snapshot.assignment_awaiting_user,
        assignment_judge_flagged_only=snapshot.assignment_judge_flagged_only,
        assignment_user_confirmed=snapshot.assignment_user_confirmed,
        mlflow_turn_runs_sampled=snapshot.mlflow_turn_runs_sampled,
        mlflow_required_param_coverage_pct=snapshot.mlflow_required_param_coverage_pct,
        mlflow_optional_missing_count=snapshot.mlflow_optional_missing_count,
    )


@router.get("/health", response_model=EvalHealthOut)
def get_eval_health(
    _user: Annotated[str, Depends(require_leadership_user)],
) -> EvalHealthOut:
    _ensure_enabled()
    try:
        snapshot = fetch_eval_health()
    except Exception:
        logger.warning("eval health fetch failed", exc_info=True)
        raise HTTPException(status_code=502, detail="failed to load eval health") from None
    return _to_out(snapshot)
