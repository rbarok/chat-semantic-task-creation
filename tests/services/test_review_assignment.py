"""Unit tests for assignment_source and decision_status helpers."""

from __future__ import annotations

from services.review_assignment import (
    compute_assignment_source,
    compute_decision_status,
)


def test_assignment_user_confirmed():
    assert (
        compute_assignment_source(
            user_action=None,
            authoritative_decision="user",
            capture_proposed_task=True,
            judge_assignable=True,
            has_confirmed_task=True,
        )
        == "user_confirmed_task"
    )


def test_assignment_awaiting_user():
    assert (
        compute_assignment_source(
            user_action=None,
            authoritative_decision="pending",
            capture_proposed_task=False,
            judge_assignable=True,
            has_confirmed_task=False,
        )
        == "awaiting_user"
    )


def test_assignment_user_dismissed():
    assert (
        compute_assignment_source(
            user_action="ignored",
            authoritative_decision="user",
            capture_proposed_task=True,
            judge_assignable=True,
            has_confirmed_task=False,
        )
        == "user_dismissed"
    )


def test_decision_status_user_decided():
    assert (
        compute_decision_status(
            user_action="ignored",
            authoritative_decision="user",
            capture_proposed_task=True,
            judge_assignable=True,
        )
        == "user_decided"
    )

