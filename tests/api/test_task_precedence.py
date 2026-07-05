"""Direct lane user-precedence tests — user wins over judge (T48)."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from api.deps import get_message_repository, get_task_proposal_repository
from api.deps import get_task_proposal_repository as get_tasks_proposal_repo
from api.deps import get_task_repository
from main import app
from repositories.messages import MessageRepository
from repositories.task_proposals import TaskProposalRow
from repositories.tasks import TaskRow
from repositories.turn_eval_events import apply_direct_lane_user_action


class FakeMessageRepository(MessageRepository):
    def __init__(self) -> None:
        self.owners: dict[UUID, str] = {}

    def get_session_user_id(self, session_id: UUID) -> str | None:
        return self.owners.get(session_id)


class FakeTaskProposalRepository:
    def __init__(self) -> None:
        self.proposals: dict[UUID, TaskProposalRow] = {}

    def seed_pending(self, proposal_id: UUID | None = None) -> TaskProposalRow:
        proposal_id = proposal_id or uuid4()
        session_id = uuid4()
        now = datetime.now(timezone.utc)
        row = TaskProposalRow(
            id=proposal_id,
            session_id=session_id,
            message_id=None,
            title="Call customer",
            description="Follow up",
            payload=None,
            status="pending",
            created_at=now,
            updated_at=now,
        )
        self.proposals[proposal_id] = row
        return row

    def get_proposal(self, proposal_id: UUID) -> TaskProposalRow | None:
        return self.proposals.get(proposal_id)

    def update_status(self, proposal_id: UUID, status: str) -> TaskProposalRow | None:
        row = self.proposals.get(proposal_id)
        if row is None:
            return None
        updated = TaskProposalRow(
            id=row.id,
            session_id=row.session_id,
            message_id=row.message_id,
            title=row.title,
            description=row.description,
            payload=row.payload,
            status=status,
            created_at=row.created_at,
            updated_at=datetime.now(timezone.utc),
        )
        self.proposals[proposal_id] = updated
        return updated

    def create_proposal(self, *, session_id, title, description=None, message_id=None, payload=None):
        proposal_id = uuid4()
        now = datetime.now(timezone.utc)
        row = TaskProposalRow(
            id=proposal_id,
            session_id=session_id,
            message_id=message_id,
            title=title,
            description=description,
            payload=payload,
            status="pending",
            created_at=now,
            updated_at=now,
        )
        self.proposals[proposal_id] = row
        return row


class FakeTaskRepository:
    def __init__(self) -> None:
        self.tasks: dict[UUID, TaskRow] = {}
        self.by_proposal: dict[UUID, UUID] = {}

    def create_task(self, *, user_id, title, description, proposal_id=None) -> TaskRow:
        task_id = uuid4()
        now = datetime.now(timezone.utc)
        row = TaskRow(
            id=task_id,
            proposal_id=proposal_id,
            user_id=user_id,
            title=title,
            description=description,
            status="open",
            confirmed_at=now,
            created_at=now,
            updated_at=now,
        )
        self.tasks[task_id] = row
        if proposal_id is not None:
            self.by_proposal[proposal_id] = task_id
        return row

    def get_task(self, task_id: UUID) -> TaskRow | None:
        return self.tasks.get(task_id)


class FakeTurnRoutingRepository:
    def __init__(self, routing: dict | None = None) -> None:
        self.routing = routing
        self.patched: list[dict] = []

    def get_by_assistant_message(self, *, session_id, assistant_message_id):
        if self.routing and self.routing.get("assistant_message_id") == assistant_message_id:
            return _RoutingView(self.routing)
        return None

    def get_latest_unresolved(self, *, session_id):
        if self.routing and self.routing.get("session_id") == session_id:
            return _RoutingView(self.routing)
        return None

    def patch_user_action(self, *, session_id, user_message_id, user_action):
        self.patched.append(
            {
                "session_id": session_id,
                "user_message_id": user_message_id,
                "user_action": user_action,
            }
        )
        judge_assignable = self.routing.get("judge_assignable")
        if user_action == "accepted" and judge_assignable is False:
            overrides = True
        elif user_action == "rejected" and judge_assignable is True:
            overrides = True
        else:
            overrides = False if judge_assignable is not None else None
        return _RoutingView(
            {
                **self.routing,
                "user_action": user_action,
                "authoritative_decision": "user",
                "user_overrides_judge": overrides,
            }
        )


class _RoutingView:
    def __init__(self, data: dict) -> None:
        self.id = data["id"]
        self.session_id = data["session_id"]
        self.user_message_id = data["user_message_id"]
        self.assistant_message_id = data.get("assistant_message_id")
        self.user_action = data.get("user_action")
        self.authoritative_decision = data.get("authoritative_decision", "user")
        self.user_overrides_judge = data.get("user_overrides_judge")


class FakeTurnEvalQueueRepository:
    def __init__(self, queue: dict | None = None) -> None:
        self.queue = queue
        self.requeued: list[UUID] = []

    def get_by_session_user_message(self, *, session_id, user_message_id):
        if self.queue and self.queue.get("user_message_id") == user_message_id:
            return _QueueView(self.queue)
        return None

    def requeue_for_mlflow(self, *, queue_id):
        self.requeued.append(queue_id)


class _QueueView:
    def __init__(self, data: dict) -> None:
        self.id = data["id"]
        self.status = data["status"]


class FakeTurnEvalEventsRepository:
    def __init__(self) -> None:
        self.events: list[dict] = []

    def insert_event(self, **kwargs):
        self.events.append(kwargs)
        return type("Event", (), {"id": uuid4(), **kwargs})()


def test_apply_direct_lane_user_accept_overrides_judge():
    session_id = uuid4()
    user_message_id = uuid4()
    routing = {
        "id": uuid4(),
        "session_id": session_id,
        "user_message_id": user_message_id,
        "assistant_message_id": uuid4(),
        "judge_assignable": False,
    }
    routing_repo = FakeTurnRoutingRepository(routing)
    events_repo = FakeTurnEvalEventsRepository()

    apply_direct_lane_user_action(
        session_id=session_id,
        user_action="accepted",
        proposal_id=uuid4(),
        task_id=uuid4(),
        routing_repo=routing_repo,
        queue_repo=FakeTurnEvalQueueRepository(),
        events_repo=events_repo,
    )

    assert routing_repo.patched[0]["user_action"] == "accepted"
    assert events_repo.events[0]["event_type"] == "task_confirmed"
    assert events_repo.events[0]["authoritative_decision"] == "user"
    assert events_repo.events[0]["user_overrides_judge"] is True


def test_apply_direct_lane_user_reject_overrides_judge():
    session_id = uuid4()
    user_message_id = uuid4()
    routing = {
        "id": uuid4(),
        "session_id": session_id,
        "user_message_id": user_message_id,
        "judge_assignable": True,
    }
    routing_repo = FakeTurnRoutingRepository(routing)
    events_repo = FakeTurnEvalEventsRepository()

    apply_direct_lane_user_action(
        session_id=session_id,
        user_action="rejected",
        proposal_id=uuid4(),
        routing_repo=routing_repo,
        queue_repo=FakeTurnEvalQueueRepository(),
        events_repo=events_repo,
    )

    assert events_repo.events[0]["event_type"] == "task_rejected"
    assert events_repo.events[0]["user_overrides_judge"] is True


def test_apply_direct_lane_requeues_mlflow_when_queue_done():
    session_id = uuid4()
    user_message_id = uuid4()
    queue_id = uuid4()
    routing = {
        "id": uuid4(),
        "session_id": session_id,
        "user_message_id": user_message_id,
        "judge_assignable": True,
    }
    queue_repo = FakeTurnEvalQueueRepository(
        {"id": queue_id, "user_message_id": user_message_id, "status": "done"}
    )

    apply_direct_lane_user_action(
        session_id=session_id,
        user_action="rejected",
        routing_repo=FakeTurnRoutingRepository(routing),
        queue_repo=queue_repo,
        events_repo=FakeTurnEvalEventsRepository(),
    )

    assert queue_repo.requeued == [queue_id]


@pytest.fixture
def precedence_client():
    proposals = FakeTaskProposalRepository()
    tasks = FakeTaskRepository()
    messages = FakeMessageRepository()
    app.dependency_overrides[get_tasks_proposal_repo] = lambda: proposals
    app.dependency_overrides[get_task_proposal_repository] = lambda: proposals
    app.dependency_overrides[get_task_repository] = lambda: tasks
    app.dependency_overrides[get_message_repository] = lambda: messages
    yield TestClient(app), proposals, tasks, messages
    app.dependency_overrides.clear()


def test_user_accept_succeeds_and_records_direct_lane(precedence_client):
    client, proposals, _tasks, messages = precedence_client
    session_id = uuid4()
    now = datetime.now(timezone.utc)
    proposal_id = uuid4()
    proposals.proposals[proposal_id] = TaskProposalRow(
        id=proposal_id,
        session_id=session_id,
        message_id=None,
        title="Follow up",
        description=None,
        payload=None,
        status="pending",
        created_at=now,
        updated_at=now,
    )
    messages.owners[session_id] = "user-1"

    with patch("api.tasks.apply_direct_lane_user_action") as direct_lane:
        response = client.post(
            "/api/tasks",
            json={
                "user_id": "user-1",
                "user_confirmed": True,
                "proposal_id": str(proposal_id),
            },
        )

    assert response.status_code == 201
    direct_lane.assert_called_once()
    kwargs = direct_lane.call_args.kwargs
    assert kwargs["session_id"] == session_id
    assert kwargs["user_action"] == "accepted"
    assert kwargs["proposal_id"] == proposal_id


def test_user_accept_not_blocked_by_judge_assignable_false(precedence_client):
    """AML.TA0011 — confirm gate never consults judge."""
    client, proposals, _tasks, messages = precedence_client
    proposal = proposals.seed_pending()
    messages.owners[proposal.session_id] = "user-1"
    with patch("api.tasks.apply_direct_lane_user_action"):
        response = client.post(
            "/api/tasks",
            json={
                "user_id": "user-1",
                "user_confirmed": True,
                "proposal_id": str(proposal.id),
            },
        )
    assert response.status_code == 201


def test_reject_proposal_records_direct_lane(precedence_client):
    client, proposals, _tasks, _messages = precedence_client
    session_id = uuid4()
    created = client.post(
        "/api/task-proposals",
        json={"session_id": str(session_id), "title": "Draft"},
    ).json()

    with patch("api.task_proposals.apply_direct_lane_user_action") as direct_lane:
        response = client.patch(
            f"/api/task-proposals/{created['id']}",
            json={"status": "rejected"},
        )

    assert response.status_code == 200
    direct_lane.assert_called_once()
    assert direct_lane.call_args.kwargs["user_action"] == "rejected"
