"""Leadership assignment labels — derived from turn_routing + task state."""

from __future__ import annotations

from typing import Literal

AssignmentSource = Literal[
    "user_confirmed_task",
    "user_rejected",
    "user_dismissed",
    "awaiting_user",
    "judge_flagged_only",
    "capture_proposal_only",
    "no_assignment_signal",
]

DecisionStatus = Literal[
    "awaiting_user",
    "user_decided",
    "no_proposal",
    "judge_only",
]


def compute_assignment_source(
    *,
    user_action: str | None,
    authoritative_decision: str,
    capture_proposed_task: bool,
    judge_assignable: bool | None,
    has_confirmed_task: bool,
) -> AssignmentSource:
    if has_confirmed_task or user_action == "accepted":
        return "user_confirmed_task"
    if user_action == "rejected":
        return "user_rejected"
    if user_action == "ignored":
        return "user_dismissed"
    if authoritative_decision == "pending" and (capture_proposed_task or judge_assignable is True):
        return "awaiting_user"
    if judge_assignable is True:
        return "judge_flagged_only"
    if capture_proposed_task:
        return "capture_proposal_only"
    return "no_assignment_signal"


def compute_decision_status(
    *,
    user_action: str | None,
    authoritative_decision: str,
    capture_proposed_task: bool,
    judge_assignable: bool | None,
) -> DecisionStatus:
    if user_action in {"accepted", "rejected", "ignored"} or authoritative_decision == "user":
        return "user_decided"
    if capture_proposed_task or judge_assignable is True:
        return "awaiting_user"
    if judge_assignable is not None:
        return "judge_only"
    return "no_proposal"
