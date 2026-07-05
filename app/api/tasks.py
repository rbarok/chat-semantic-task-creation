"""Task API — persist to app.tasks only after explicit user confirmation."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

import psycopg.errors
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from api.deps import get_message_repository, get_task_proposal_repository, get_task_repository
from repositories.messages import MessageRepository
from repositories.task_proposals import TaskProposalRepository
from repositories.tasks import TaskRepository, TaskRow
from repositories.turn_eval_events import apply_direct_lane_user_action

router = APIRouter(prefix="/api", tags=["tasks"])


class CreateTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1, max_length=256)
    user_confirmed: bool
    proposal_id: UUID
    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=4000)


class TaskResponse(BaseModel):
    id: UUID
    proposal_id: UUID | None
    user_id: str
    title: str
    description: str | None
    status: Literal["open", "in_progress", "done", "cancelled"]


def _to_response(row: TaskRow) -> TaskResponse:
    return TaskResponse(
        id=row.id,
        proposal_id=row.proposal_id,
        user_id=row.user_id,
        title=row.title,
        description=row.description,
        status=row.status,
    )


@router.post("/tasks", response_model=TaskResponse, status_code=201)
def create_task(
    body: CreateTaskRequest,
    tasks: Annotated[TaskRepository, Depends(get_task_repository)],
    proposals: Annotated[TaskProposalRepository, Depends(get_task_proposal_repository)],
    messages: Annotated[MessageRepository, Depends(get_message_repository)],
) -> TaskResponse:
    if body.user_confirmed is not True:
        raise HTTPException(status_code=403, detail="user confirmation required")

    proposal = proposals.get_proposal(body.proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="proposal not found")
    if proposal.status == "rejected":
        raise HTTPException(status_code=409, detail="proposal was rejected")
    if proposal.status == "accepted":
        raise HTTPException(status_code=409, detail="proposal already confirmed")

    session_owner = messages.get_session_user_id(proposal.session_id)
    if session_owner is None:
        raise HTTPException(status_code=404, detail="session not found")
    if session_owner != body.user_id:
        raise HTTPException(status_code=403, detail="proposal session ownership mismatch")

    title = body.title or proposal.title
    description = body.description if body.description is not None else proposal.description

    try:
        task = tasks.create_task(
            user_id=body.user_id,
            title=title,
            description=description,
            proposal_id=body.proposal_id,
        )
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(status_code=409, detail="task already exists for proposal") from exc

    proposals.update_status(body.proposal_id, "accepted")

    apply_direct_lane_user_action(
        session_id=proposal.session_id,
        user_action="accepted",
        proposal_id=body.proposal_id,
        task_id=task.id,
        assistant_message_id=proposal.message_id,
    )

    return _to_response(task)
