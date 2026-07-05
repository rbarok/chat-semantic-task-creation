"""Leadership Review turn actions — accept/reject without returning to Chat."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import psycopg.errors

from repositories.task_proposals import TaskProposalRepository, TaskProposalRow
from repositories.tasks import TaskRepository
from repositories.turn_eval_events import apply_direct_lane_user_action
from repositories.turn_routing import TurnRoutingRepository, TurnRoutingRow
from services.review_assignment import (
    AssignmentSource,
    DecisionStatus,
    compute_assignment_source,
    compute_decision_status,
)


class ReviewTurnActionError(Exception):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class ReviewTurnActionResult:
    routing_id: UUID
    assignment_source: AssignmentSource
    decision_status: DecisionStatus
    user_action: str
    confirmed_task_title: str | None = None


def default_review_title(routing: TurnRoutingRow) -> str:
    for candidate in (routing.capture_task_title, routing.judge_suggested_title):
        if candidate and candidate.strip():
            return candidate.strip()
    return "Task from leadership review"


def default_review_description(routing: TurnRoutingRow) -> str | None:
    if routing.capture_task_description and routing.capture_task_description.strip():
        return routing.capture_task_description.strip()
    return None


def is_leadership_review_actionable(routing: TurnRoutingRow) -> bool:
    if routing.user_action is not None:
        return False
    return routing.capture_proposed_task or routing.judge_assignable is True


def _require_actionable(routing: TurnRoutingRow) -> None:
    if routing.user_action is not None:
        raise ReviewTurnActionError("turn already decided", status_code=409)
    if not is_leadership_review_actionable(routing):
        raise ReviewTurnActionError(
            "turn is not eligible for leadership accept or reject",
            status_code=409,
        )


def _result_from_routing(
    routing: TurnRoutingRow,
    *,
    user_action: str,
    confirmed_task_title: str | None = None,
) -> ReviewTurnActionResult:
    assignment = compute_assignment_source(
        user_action=routing.user_action,
        authoritative_decision=routing.authoritative_decision,
        capture_proposed_task=routing.capture_proposed_task,
        judge_assignable=routing.judge_assignable,
        has_confirmed_task=confirmed_task_title is not None,
    )
    decision = compute_decision_status(
        user_action=routing.user_action,
        authoritative_decision=routing.authoritative_decision,
        capture_proposed_task=routing.capture_proposed_task,
        judge_assignable=routing.judge_assignable,
    )
    return ReviewTurnActionResult(
        routing_id=routing.id,
        assignment_source=assignment,
        decision_status=decision,
        user_action=user_action,
        confirmed_task_title=confirmed_task_title,
    )


def _get_or_create_pending_proposal(
    *,
    routing: TurnRoutingRow,
    proposals: TaskProposalRepository,
    title: str,
    description: str | None,
) -> TaskProposalRow:
    for row in proposals.list_by_session(routing.session_id):
        if row.message_id == routing.assistant_message_id:
            if row.status == "accepted":
                raise ReviewTurnActionError("task already confirmed for turn", status_code=409)
            if row.status == "rejected":
                raise ReviewTurnActionError("proposal was rejected", status_code=409)
            return row
    return proposals.create_proposal(
        session_id=routing.session_id,
        message_id=routing.assistant_message_id,
        title=title,
        description=description,
        payload={"source": "leadership_review"},
    )


def accept_review_turn(
    *,
    routing_id: UUID,
    user_id: str,
    title: str | None = None,
    description: str | None = None,
    routing_repo: TurnRoutingRepository | None = None,
    proposals: TaskProposalRepository | None = None,
    tasks: TaskRepository | None = None,
) -> ReviewTurnActionResult:
    routing_repo = routing_repo or TurnRoutingRepository()
    proposals = proposals or TaskProposalRepository()
    tasks = tasks or TaskRepository()

    routing = routing_repo.get_by_id(routing_id=routing_id)
    if routing is None:
        raise ReviewTurnActionError("turn not found", status_code=404)
    _require_actionable(routing)

    task_title = (title or default_review_title(routing)).strip()
    if not task_title:
        raise ReviewTurnActionError("title is required", status_code=400)
    task_description = description if description is not None else default_review_description(routing)

    proposal = _get_or_create_pending_proposal(
        routing=routing,
        proposals=proposals,
        title=task_title,
        description=task_description,
    )

    try:
        task = tasks.create_task(
            user_id=user_id,
            title=task_title,
            description=task_description,
            proposal_id=proposal.id,
        )
    except psycopg.errors.UniqueViolation as exc:
        raise ReviewTurnActionError("task already exists for proposal", status_code=409) from exc

    proposals.update_status(proposal.id, "accepted")
    apply_direct_lane_user_action(
        session_id=routing.session_id,
        user_action="accepted",
        proposal_id=proposal.id,
        task_id=task.id,
        assistant_message_id=routing.assistant_message_id,
    )

    patched = routing_repo.get_by_id(routing_id=routing_id)
    assert patched is not None
    return _result_from_routing(
        patched,
        user_action="accepted",
        confirmed_task_title=task.title,
    )


def reject_review_turn(
    *,
    routing_id: UUID,
    routing_repo: TurnRoutingRepository | None = None,
    proposals: TaskProposalRepository | None = None,
) -> ReviewTurnActionResult:
    routing_repo = routing_repo or TurnRoutingRepository()
    proposals = proposals or TaskProposalRepository()

    routing = routing_repo.get_by_id(routing_id=routing_id)
    if routing is None:
        raise ReviewTurnActionError("turn not found", status_code=404)
    _require_actionable(routing)

    proposal_id: UUID | None = None
    for row in proposals.list_by_session(routing.session_id):
        if row.message_id == routing.assistant_message_id and row.status == "pending":
            proposals.update_status(row.id, "rejected")
            proposal_id = row.id
            break

    patched = routing_repo.patch_user_action(
        session_id=routing.session_id,
        user_message_id=routing.user_message_id,
        user_action="rejected",
    )
    if patched is None:
        raise ReviewTurnActionError("turn not found", status_code=404)

    apply_direct_lane_user_action(
        session_id=routing.session_id,
        user_action="rejected",
        proposal_id=proposal_id,
        assistant_message_id=routing.assistant_message_id,
    )

    return _result_from_routing(patched, user_action="rejected")
