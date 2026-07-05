"""Leadership Review tab API — sentiment, assignment_source, dismiss."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from api.deps import (
    get_message_repository,
    get_review_turns_repository,
    get_turn_routing_repository,
)
from api.leadership_auth import require_leadership_user
from repositories.messages import MessageRepository
from repositories.review_turns import DEFAULT_LIMIT, ReviewTurnRow, ReviewTurnsRepository
from repositories.turn_eval_events import apply_direct_lane_user_action
from repositories.turn_routing import TurnRoutingRepository
from services.api_redaction import LEADERSHIP_PREVIEW_MAX, truncate_preview
from services.review_assignment import AssignmentSource, DecisionStatus, compute_assignment_source, compute_decision_status
from services.review_turn_actions import (
    ReviewTurnActionError,
    accept_review_turn,
    reject_review_turn,
)
from services.dev_features import review_tab_enabled
from services.session_ref import opaque_ref

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/review", tags=["review"])


class ReviewTurnOut(BaseModel):
    turn_ref: str
    session_ref: str
    turn_index: int
    user_message_preview: str | None
    assistant_message_preview: str | None
    capture_proposed_task: bool
    capture_task_title: str | None
    capture_task_description: str | None
    judge_assignable: bool | None
    judge_confidence: float | None
    judge_sentiment: str | None
    judge_suggested_title: str | None
    judge_themes: list[str]
    judge_rationale: str | None
    capture_judge_agreement: bool | None
    user_action: str | None
    authoritative_decision: str
    user_overrides_judge: bool | None
    proposal_ref: str | None
    proposal_status: str | None
    confirmed_task_title: str | None
    assignment_source: AssignmentSource
    decision_status: DecisionStatus
    created_at: datetime
    updated_at: datetime


class ReviewTurnsPageOut(BaseModel):
    turns: list[ReviewTurnOut]
    total: int
    limit: int
    offset: int


class DismissTurnOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_ref: str
    assignment_source: AssignmentSource
    decision_status: DecisionStatus
    user_action: Literal["ignored"]


class AcceptReviewTurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=4000)


class ReviewTurnActionOut(BaseModel):
    turn_ref: str
    assignment_source: AssignmentSource
    decision_status: DecisionStatus
    user_action: str
    confirmed_task_title: str | None = None


def _ensure_enabled() -> None:
    if not review_tab_enabled():
        raise HTTPException(status_code=403, detail="review tab is disabled")


def _to_out(row: ReviewTurnRow) -> ReviewTurnOut:
    return ReviewTurnOut(
        turn_ref=opaque_ref(row.routing_id),
        session_ref=opaque_ref(row.session_id),
        turn_index=row.turn_index,
        user_message_preview=truncate_preview(row.user_message_preview, limit=LEADERSHIP_PREVIEW_MAX),
        assistant_message_preview=truncate_preview(
            row.assistant_message_preview, limit=LEADERSHIP_PREVIEW_MAX
        ),
        capture_proposed_task=row.capture_proposed_task,
        capture_task_title=row.capture_task_title,
        capture_task_description=truncate_preview(row.capture_task_description, limit=LEADERSHIP_PREVIEW_MAX),
        judge_assignable=row.judge_assignable,
        judge_confidence=row.judge_confidence,
        judge_sentiment=row.judge_sentiment,
        judge_suggested_title=row.judge_suggested_title,
        judge_themes=row.judge_themes,
        judge_rationale=truncate_preview(row.judge_rationale, limit=LEADERSHIP_PREVIEW_MAX),
        capture_judge_agreement=row.capture_judge_agreement,
        user_action=row.user_action,
        authoritative_decision=row.authoritative_decision,
        user_overrides_judge=row.user_overrides_judge,
        proposal_ref=opaque_ref(row.proposal_id) if row.proposal_id else None,
        proposal_status=row.proposal_status,
        confirmed_task_title=row.confirmed_task_title,
        assignment_source=row.assignment_source,
        decision_status=row.decision_status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _resolve_turn_ref(
    routing_repo: TurnRoutingRepository,
    turn_ref: str,
) -> UUID:
    routing_id = routing_repo.resolve_routing_id(turn_ref)
    if routing_id is None:
        raise HTTPException(status_code=404, detail="turn not found")
    return routing_id


@router.get("/turns", response_model=ReviewTurnsPageOut)
def list_review_turns(
    _user: Annotated[str, Depends(require_leadership_user)],
    repo: Annotated[ReviewTurnsRepository, Depends(get_review_turns_repository)],
    messages: Annotated[MessageRepository, Depends(get_message_repository)],
    limit: Annotated[int, Query(ge=1, le=100)] = DEFAULT_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
    session_ref: Annotated[str | None, Query(min_length=12, max_length=12)] = None,
    sentiment: Annotated[str | None, Query()] = None,
    judge_assignable: Annotated[bool | None, Query()] = None,
    awaiting_user: Annotated[bool | None, Query()] = None,
    assignment_source: Annotated[AssignmentSource | None, Query()] = None,
) -> ReviewTurnsPageOut:
    _ensure_enabled()
    session_id = None
    if session_ref is not None:
        session_id = messages.resolve_session_id(session_ref)
        if session_id is None:
            raise HTTPException(status_code=404, detail="session not found")
    try:
        page = repo.list_turns(
            limit=limit,
            offset=offset,
            session_id=session_id,
            sentiment=sentiment,
            judge_assignable=judge_assignable,
            awaiting_user=awaiting_user,
            assignment_source=assignment_source,
        )
    except Exception:
        logger.warning("review turns fetch failed", exc_info=True)
        raise HTTPException(status_code=502, detail="failed to load review turns") from None

    return ReviewTurnsPageOut(
        turns=[_to_out(row) for row in page.turns],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.patch("/turns/{turn_ref}/dismiss", response_model=DismissTurnOut)
def dismiss_review_turn(
    turn_ref: str,
    _user: Annotated[str, Depends(require_leadership_user)],
    routing_repo: Annotated[TurnRoutingRepository, Depends(get_turn_routing_repository)],
) -> DismissTurnOut:
    _ensure_enabled()
    routing_id = _resolve_turn_ref(routing_repo, turn_ref)
    existing = routing_repo.get_by_id(routing_id=routing_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="turn not found")
    if existing.user_action is not None:
        raise HTTPException(status_code=409, detail="turn already decided")

    patched = routing_repo.patch_user_action(
        session_id=existing.session_id,
        user_message_id=existing.user_message_id,
        user_action="ignored",
    )
    if patched is None:
        raise HTTPException(status_code=404, detail="turn not found")

    apply_direct_lane_user_action(
        session_id=existing.session_id,
        user_action="ignored",
        assistant_message_id=existing.assistant_message_id,
    )

    assignment = compute_assignment_source(
        user_action=patched.user_action,
        authoritative_decision=patched.authoritative_decision,
        capture_proposed_task=patched.capture_proposed_task,
        judge_assignable=patched.judge_assignable,
        has_confirmed_task=False,
    )
    decision = compute_decision_status(
        user_action=patched.user_action,
        authoritative_decision=patched.authoritative_decision,
        capture_proposed_task=patched.capture_proposed_task,
        judge_assignable=patched.judge_assignable,
    )

    return DismissTurnOut(
        turn_ref=opaque_ref(patched.id),
        assignment_source=assignment,
        decision_status=decision,
        user_action="ignored",
    )


@router.post("/turns/{turn_ref}/accept", response_model=ReviewTurnActionOut)
def accept_turn_from_review(
    turn_ref: str,
    body: AcceptReviewTurnRequest,
    user: Annotated[str, Depends(require_leadership_user)],
    routing_repo: Annotated[TurnRoutingRepository, Depends(get_turn_routing_repository)],
) -> ReviewTurnActionOut:
    _ensure_enabled()
    routing_id = _resolve_turn_ref(routing_repo, turn_ref)
    try:
        result = accept_review_turn(
            routing_id=routing_id,
            user_id=user,
            title=body.title,
            description=body.description,
        )
    except ReviewTurnActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except Exception:
        logger.warning("review accept failed", exc_info=True)
        raise HTTPException(status_code=502, detail="failed to accept review turn") from None
    return ReviewTurnActionOut(
        turn_ref=opaque_ref(result.routing_id),
        assignment_source=result.assignment_source,
        decision_status=result.decision_status,
        user_action=result.user_action,
        confirmed_task_title=result.confirmed_task_title,
    )


@router.post("/turns/{turn_ref}/reject", response_model=ReviewTurnActionOut)
def reject_turn_from_review(
    turn_ref: str,
    _user: Annotated[str, Depends(require_leadership_user)],
    routing_repo: Annotated[TurnRoutingRepository, Depends(get_turn_routing_repository)],
) -> ReviewTurnActionOut:
    _ensure_enabled()
    routing_id = _resolve_turn_ref(routing_repo, turn_ref)
    try:
        result = reject_review_turn(routing_id=routing_id)
    except ReviewTurnActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except Exception:
        logger.warning("review reject failed", exc_info=True)
        raise HTTPException(status_code=502, detail="failed to reject review turn") from None
    return ReviewTurnActionOut(
        turn_ref=opaque_ref(result.routing_id),
        assignment_source=result.assignment_source,
        decision_status=result.decision_status,
        user_action=result.user_action,
        confirmed_task_title=result.confirmed_task_title,
    )
