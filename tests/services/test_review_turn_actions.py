"""Review turn action service tests."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from repositories.turn_routing import TurnRoutingRow
from services.review_turn_actions import (
    ReviewTurnActionError,
    accept_review_turn,
    default_review_title,
    is_leadership_review_actionable,
    reject_review_turn,
)


def _routing(**overrides) -> TurnRoutingRow:
    now = datetime.now(timezone.utc)
    base = dict(
        id=uuid4(),
        session_id=uuid4(),
        user_message_id=uuid4(),
        assistant_message_id=uuid4(),
        turn_index=0,
        capture_proposed_task=False,
        capture_task_title=None,
        capture_task_description=None,
        judge_assignable=True,
        judge_confidence=0.9,
        judge_sentiment="positive",
        judge_suggested_title="Ship hotfix",
        judge_themes=["ops"],
        judge_rationale="Actionable",
        judge_endpoint="judge",
        judge_latency_ms=100.0,
        capture_judge_agreement=False,
        judge_routing="route_conversation_analysis",
        user_action=None,
        authoritative_decision="pending",
        user_overrides_judge=None,
        analysis_id=None,
        mlflow_run_id=None,
        created_at=now,
        updated_at=now,
    )
    base.update(overrides)
    return TurnRoutingRow(**base)


class FakeRoutingRepo:
    def __init__(self, routing: TurnRoutingRow):
        self.routing = routing

    def get_by_id(self, *, routing_id):
        if routing_id != self.routing.id:
            return None
        return self.routing

    def patch_user_action(self, *, session_id, user_message_id, user_action):
        self.routing = TurnRoutingRow(
            **{
                **self.routing.__dict__,
                "user_action": user_action,
                "authoritative_decision": "user",
            }
        )
        return self.routing


class FakeProposalRepo:
    def __init__(self):
        self.proposals = []
        self.created = False

    def list_by_session(self, session_id):
        return [p for p in self.proposals if p.session_id == session_id]

    def create_proposal(self, *, session_id, title, description=None, message_id=None, payload=None):
        from repositories.task_proposals import TaskProposalRow

        row = TaskProposalRow(
            id=uuid4(),
            session_id=session_id,
            message_id=message_id,
            title=title,
            description=description,
            payload=payload,
            status="pending",
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        self.proposals.append(row)
        self.created = True
        return row

    def update_status(self, proposal_id, status):
        from repositories.task_proposals import TaskProposalRow

        for idx, row in enumerate(self.proposals):
            if row.id == proposal_id:
                updated = TaskProposalRow(**{**row.__dict__, "status": status})
                self.proposals[idx] = updated
                return updated
        return None


class FakeTaskRepo:
    def __init__(self):
        self.tasks = []

    def create_task(self, *, user_id, title, description, proposal_id):
        from repositories.tasks import TaskRow

        row = TaskRow(
            id=uuid4(),
            proposal_id=proposal_id,
            user_id=user_id,
            title=title,
            description=description,
            status="open",
            confirmed_at=datetime.now(timezone.utc),
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        self.tasks.append(row)
        return row


def test_default_review_title_uses_judge_suggestion():
    routing = _routing(capture_task_title=None, judge_suggested_title="Deploy fix")
    assert default_review_title(routing) == "Deploy fix"


def test_is_leadership_review_actionable_for_judge_flag():
    assert is_leadership_review_actionable(_routing()) is True
    assert is_leadership_review_actionable(_routing(judge_assignable=None, capture_proposed_task=False)) is False


def test_accept_review_turn_creates_proposal_and_task(monkeypatch):
    routing = _routing()
    routing_repo = FakeRoutingRepo(routing)
    proposals = FakeProposalRepo()
    tasks = FakeTaskRepo()
    monkeypatch.setattr(
        "services.review_turn_actions.apply_direct_lane_user_action",
        lambda **kwargs: None,
    )

    result = accept_review_turn(
        routing_id=routing.id,
        user_id="leadership@example.com",
        routing_repo=routing_repo,
        proposals=proposals,
        tasks=tasks,
    )

    assert proposals.created is True
    assert len(tasks.tasks) == 1
    assert result.user_action == "accepted"
    assert result.confirmed_task_title == "Ship hotfix"


def test_reject_review_turn_patches_routing(monkeypatch):
    routing = _routing()
    routing_repo = FakeRoutingRepo(routing)
    proposals = FakeProposalRepo()
    monkeypatch.setattr(
        "services.review_turn_actions.apply_direct_lane_user_action",
        lambda **kwargs: None,
    )

    result = reject_review_turn(
        routing_id=routing.id,
        routing_repo=routing_repo,
        proposals=proposals,
    )

    assert result.user_action == "rejected"
    assert result.assignment_source == "user_rejected"


def test_accept_already_decided_raises():
    routing = _routing(user_action="ignored")
    with pytest.raises(ReviewTurnActionError) as exc:
        accept_review_turn(
            routing_id=routing.id,
            user_id="leadership@example.com",
            routing_repo=FakeRoutingRepo(routing),
        )
    assert exc.value.status_code == 409
