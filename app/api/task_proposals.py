"""Task proposal API — store and review proposals only (no app.tasks writes)."""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from api.deps import get_task_proposal_repository
from repositories.task_proposals import TaskProposalRepository, TaskProposalRow
from repositories.turn_eval_events import apply_direct_lane_user_action

router = APIRouter(prefix="/api", tags=["task-proposals"])


class CreateTaskProposalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    title: str = Field(min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=4000)
    message_id: UUID | None = None
    payload: dict[str, Any] | None = None


class TaskProposalResponse(BaseModel):
    id: UUID
    session_id: UUID
    message_id: UUID | None
    title: str
    description: str | None
    payload: dict[str, Any] | None
    status: Literal["pending", "accepted", "rejected"]


class RejectTaskProposalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["rejected"]


def _to_response(row: TaskProposalRow) -> TaskProposalResponse:
    return TaskProposalResponse(
        id=row.id,
        session_id=row.session_id,
        message_id=row.message_id,
        title=row.title,
        description=row.description,
        payload=row.payload,
        status=row.status,
    )


@router.post("/task-proposals", response_model=TaskProposalResponse, status_code=201)
def create_task_proposal(
    body: CreateTaskProposalRequest,
    repo: Annotated[TaskProposalRepository, Depends(get_task_proposal_repository)],
) -> TaskProposalResponse:
    row = repo.create_proposal(
        session_id=body.session_id,
        title=body.title,
        description=body.description,
        message_id=body.message_id,
        payload=body.payload,
    )
    return _to_response(row)


@router.get("/task-proposals/{proposal_id}", response_model=TaskProposalResponse)
def get_task_proposal(
    proposal_id: UUID,
    repo: Annotated[TaskProposalRepository, Depends(get_task_proposal_repository)],
) -> TaskProposalResponse:
    row = repo.get_proposal(proposal_id)
    if row is None:
        raise HTTPException(status_code=404, detail="proposal not found")
    return _to_response(row)


@router.get("/task-proposals", response_model=list[TaskProposalResponse])
def list_task_proposals(
    session_id: Annotated[UUID, Query()],
    repo: Annotated[TaskProposalRepository, Depends(get_task_proposal_repository)],
) -> list[TaskProposalResponse]:
    rows = repo.list_by_session(session_id)
    return [_to_response(row) for row in rows]


@router.patch("/task-proposals/{proposal_id}", response_model=TaskProposalResponse)
def reject_task_proposal(
    proposal_id: UUID,
    body: RejectTaskProposalRequest,
    repo: Annotated[TaskProposalRepository, Depends(get_task_proposal_repository)],
) -> TaskProposalResponse:
    existing = repo.get_proposal(proposal_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="proposal not found")

    row = repo.update_status(proposal_id, body.status)
    assert row is not None

    apply_direct_lane_user_action(
        session_id=row.session_id,
        user_action="rejected",
        proposal_id=proposal_id,
        assistant_message_id=row.message_id,
    )

    return _to_response(row)
