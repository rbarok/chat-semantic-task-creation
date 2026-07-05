"""Task confirmation gate tests — no persist without user_confirmed."""

from __future__ import annotations

from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from api.deps import get_message_repository, get_task_proposal_repository
from api.deps import get_task_repository
from main import app
from tests.fakes import FakeMessageRepository, FakeTaskProposalRepository, FakeTaskRepository


@pytest.fixture
def fake_proposals() -> FakeTaskProposalRepository:
    return FakeTaskProposalRepository()


@pytest.fixture
def fake_tasks() -> FakeTaskRepository:
    return FakeTaskRepository()


@pytest.fixture
def fake_messages() -> FakeMessageRepository:
    return FakeMessageRepository()


@pytest.fixture
def client(
    fake_proposals: FakeTaskProposalRepository,
    fake_tasks: FakeTaskRepository,
    fake_messages: FakeMessageRepository,
):
    def _messages_dep() -> FakeMessageRepository:
        fake_messages.owner_by_session = dict(fake_proposals.session_owners)
        return fake_messages

    app.dependency_overrides[get_task_proposal_repository] = lambda: fake_proposals
    app.dependency_overrides[get_task_repository] = lambda: fake_tasks
    app.dependency_overrides[get_message_repository] = _messages_dep
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_rejects_task_without_user_confirmed(client, fake_proposals):
    proposal = fake_proposals.seed_pending()
    response = client.post(
        "/api/tasks",
        json={
            "user_id": "user-1",
            "user_confirmed": False,
            "proposal_id": str(proposal.id),
        },
    )
    assert response.status_code == 403


def test_rejects_task_when_confirm_flag_missing(client, fake_proposals):
    proposal = fake_proposals.seed_pending()
    response = client.post(
        "/api/tasks",
        json={
            "user_id": "user-1",
            "proposal_id": str(proposal.id),
        },
    )
    assert response.status_code == 422


def test_creates_task_when_user_confirmed(client, fake_proposals, fake_tasks):
    proposal = fake_proposals.seed_pending()
    response = client.post(
        "/api/tasks",
        json={
            "user_id": "user-1",
            "user_confirmed": True,
            "proposal_id": str(proposal.id),
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["title"] == "Call customer"
    assert body["proposal_id"] == str(proposal.id)
    assert UUID(body["id"]) in fake_tasks.tasks
    assert fake_proposals.proposals[proposal.id].status == "accepted"


def test_rejects_task_when_session_owner_mismatch(client, fake_proposals):
    proposal = fake_proposals.seed_pending(user_id="owner-a")
    response = client.post(
        "/api/tasks",
        json={
            "user_id": "user-b",
            "user_confirmed": True,
            "proposal_id": str(proposal.id),
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "proposal session ownership mismatch"


def test_tasks_use_parameterized_repository_only():
    import inspect

    from repositories import tasks as repo

    source = inspect.getsource(repo).lower()
    assert "insert into app.tasks" in source
    assert "%s" in source
    assert "f\"" not in source
    assert "f'" not in source
