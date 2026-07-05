"""Review turns API tests."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from api.deps import get_review_turns_repository, get_turn_routing_repository
from main import app
from repositories.review_turns import ReviewTurnRow, ReviewTurnsPage
from repositories.turn_routing import TurnRoutingRow
from services.session_ref import opaque_ref

client = TestClient(app)
LEADERSHIP_HEADERS = {"X-Leadership-User-Id": "dev-user"}


@pytest.fixture(autouse=True)
def review_env(monkeypatch):
    monkeypatch.setenv("REVIEW_TAB_ENABLED", "1")
    monkeypatch.setenv("BUNDLE_TARGET", "dev")
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "dev-user")


def _sample_turn(**overrides) -> ReviewTurnRow:
    now = datetime.now(timezone.utc)
    base = dict(
        routing_id=uuid4(),
        session_id=uuid4(),
        turn_index=1,
        user_message_preview="hello",
        assistant_message_preview="hi",
        capture_proposed_task=True,
        capture_task_title="Deploy",
        capture_task_description=None,
        judge_assignable=True,
        judge_confidence=0.9,
        judge_sentiment="positive",
        judge_suggested_title="Ship fix",
        judge_themes=["ops"],
        judge_rationale="Looks actionable",
        capture_judge_agreement=True,
        user_action=None,
        authoritative_decision="pending",
        user_overrides_judge=None,
        proposal_id=uuid4(),
        proposal_status="pending",
        confirmed_task_title=None,
        assignment_source="awaiting_user",
        decision_status="awaiting_user",
        created_at=now,
        updated_at=now,
    )
    base.update(overrides)
    return ReviewTurnRow(**base)


class FakeReviewRepo:
    def list_turns(self, **kwargs):
        return ReviewTurnsPage(turns=[_sample_turn()], total=1, limit=30, offset=0)


class FakeRoutingRepo:
    def __init__(self):
        self.routing = TurnRoutingRow(
            id=uuid4(),
            session_id=uuid4(),
            user_message_id=uuid4(),
            assistant_message_id=uuid4(),
            turn_index=1,
            capture_proposed_task=True,
            capture_task_title="Deploy",
            capture_task_description=None,
            judge_assignable=True,
            judge_confidence=0.9,
            judge_sentiment="positive",
            judge_suggested_title=None,
            judge_themes=["ops"],
            judge_rationale="Looks actionable",
            judge_endpoint=None,
            judge_latency_ms=None,
            capture_judge_agreement=True,
            judge_routing="route_conversation_analysis",
            user_action=None,
            authoritative_decision="pending",
            user_overrides_judge=None,
            analysis_id=None,
            mlflow_run_id=None,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        self.dismissed = False

    def get_by_id(self, *, routing_id):
        if routing_id != self.routing.id:
            return None
        return self.routing

    def resolve_routing_id(self, turn_ref: str):
        from services.session_ref import matches_opaque_ref

        if matches_opaque_ref(self.routing.id, turn_ref):
            return self.routing.id
        return None

    def patch_user_action(self, *, session_id, user_message_id, user_action):
        if session_id != self.routing.session_id:
            return None
        self.routing = TurnRoutingRow(
            **{
                **self.routing.__dict__,
                "user_action": user_action,
                "authoritative_decision": "user",
            }
        )
        self.dismissed = True
        return self.routing


def test_review_turns_disabled_returns_403(monkeypatch):
    monkeypatch.setenv("REVIEW_TAB_ENABLED", "0")
    response = client.get("/api/review/turns", headers=LEADERSHIP_HEADERS)
    assert response.status_code == 403


def test_review_turns_requires_leadership():
    response = client.get("/api/review/turns")
    assert response.status_code == 401


def test_review_turns_returns_page():
    app.dependency_overrides[get_review_turns_repository] = lambda: FakeReviewRepo()
    try:
        response = client.get("/api/review/turns", headers=LEADERSHIP_HEADERS)
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        turn = body["turns"][0]
        assert turn["assignment_source"] == "awaiting_user"
        assert turn["decision_status"] == "awaiting_user"
        assert "turn_ref" in turn
        assert "routing_id" not in turn
        assert "session_id" not in turn
        assert len(turn["turn_ref"]) == 12
        assert len(turn["user_message_preview"]) <= 200
    finally:
        app.dependency_overrides.clear()


def test_dismiss_turn(monkeypatch):
    routing_repo = FakeRoutingRepo()
    app.dependency_overrides[get_turn_routing_repository] = lambda: routing_repo
    monkeypatch.setattr(
        "api.review_turns.apply_direct_lane_user_action",
        lambda **kwargs: None,
    )
    try:
        response = client.patch(
            f"/api/review/turns/{opaque_ref(routing_repo.routing.id)}/dismiss",
            headers=LEADERSHIP_HEADERS,
        )
        assert response.status_code == 200
        body = response.json()
        assert body["user_action"] == "ignored"
        assert body["assignment_source"] == "user_dismissed"
        assert body["decision_status"] == "user_decided"
        assert routing_repo.dismissed is True
    finally:
        app.dependency_overrides.clear()


def test_accept_review_turn(monkeypatch):
    from services.review_turn_actions import ReviewTurnActionResult

    routing_repo = FakeRoutingRepo()
    app.dependency_overrides[get_turn_routing_repository] = lambda: routing_repo
    result = ReviewTurnActionResult(
        routing_id=routing_repo.routing.id,
        assignment_source="user_confirmed_task",
        decision_status="user_decided",
        user_action="accepted",
        confirmed_task_title="Ship fix",
    )
    monkeypatch.setattr("api.review_turns.accept_review_turn", lambda **kwargs: result)

    try:
        response = client.post(
            f"/api/review/turns/{opaque_ref(result.routing_id)}/accept",
            headers=LEADERSHIP_HEADERS,
            json={"title": "Ship fix", "description": None},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["user_action"] == "accepted"
        assert body["confirmed_task_title"] == "Ship fix"
    finally:
        app.dependency_overrides.clear()


def test_reject_review_turn(monkeypatch):
    from services.review_turn_actions import ReviewTurnActionResult

    routing_repo = FakeRoutingRepo()
    app.dependency_overrides[get_turn_routing_repository] = lambda: routing_repo
    routing_id = routing_repo.routing.id
    result = ReviewTurnActionResult(
        routing_id=routing_id,
        assignment_source="user_rejected",
        decision_status="user_decided",
        user_action="rejected",
    )
    monkeypatch.setattr("api.review_turns.reject_review_turn", lambda **kwargs: result)

    try:
        response = client.post(
            f"/api/review/turns/{opaque_ref(routing_id)}/reject",
            headers=LEADERSHIP_HEADERS,
        )
        assert response.status_code == 200
        assert response.json()["assignment_source"] == "user_rejected"
    finally:
        app.dependency_overrides.clear()
