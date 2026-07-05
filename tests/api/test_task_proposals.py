"""Task proposal API tests — proposals only, no task promotion."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from api.deps import get_task_proposal_repository
from main import app
from tests.fakes import FakeTaskProposalRepository


@pytest.fixture
def fake_repo() -> FakeTaskProposalRepository:
    return FakeTaskProposalRepository()


@pytest.fixture
def client(fake_repo: FakeTaskProposalRepository):
    app.dependency_overrides[get_task_proposal_repository] = lambda: fake_repo
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_create_proposal(client, fake_repo):
    session_id = uuid4()
    response = client.post(
        "/api/task-proposals",
        json={
            "session_id": str(session_id),
            "title": "Ship fix",
            "description": "Deploy patch",
        },
    )
    assert response.status_code == 201
    assert len(fake_repo.proposals) == 1


def test_list_proposals_by_session(client, fake_repo):
    session_id = uuid4()
    fake_repo.create_proposal(session_id=session_id, title="One")
    fake_repo.create_proposal(session_id=session_id, title="Two")
    response = client.get(f"/api/task-proposals?session_id={session_id}")
    assert response.status_code == 200
    assert len(response.json()) == 2


def test_reject_proposal(client, fake_repo):
    row = fake_repo.create_proposal(session_id=uuid4(), title="Skip")
    response = client.patch(
        f"/api/task-proposals/{row.id}",
        json={"status": "rejected"},
    )
    assert response.status_code == 200
    assert fake_repo.proposals[row.id].status == "rejected"


def test_proposals_api_has_no_task_insert():
    import inspect

    from api import task_proposals as mod

    source = inspect.getsource(mod).lower()
    assert "insert into app.tasks" not in source
