"""Integration tests — chat → proposal → confirmed task (AML.TA0011 regression guard)."""

from __future__ import annotations

import os
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from api.deps import (
    get_llm_client,
    get_message_repository,
    get_task_proposal_repository as get_proposal_repo_for_proposals,
    get_task_proposal_repository as get_proposal_repo_for_tasks,
    get_task_repository,
    get_turn_eval_queue_repository,
)
from main import app
from repositories.lakebase_connect import LakebaseConfigError, default_connection_factory
from repositories.tasks import TaskRow
from tests.fakes import (
    FakeLLMClient,
    FakeMessageRepository,
    FakeTaskProposalRepository,
    FakeTaskRepository,
    FakeTurnEvalQueueRepository,
    llm_json,
)


def _tasks_for_proposal(tasks: FakeTaskRepository, proposal_id: UUID) -> list[TaskRow]:
    return [row for row in tasks.tasks.values() if row.proposal_id == proposal_id]


@pytest.fixture
def integration_client():
    messages = FakeMessageRepository()
    proposals = FakeTaskProposalRepository()
    tasks = FakeTaskRepository()
    queue = FakeTurnEvalQueueRepository()
    llm_payload = llm_json(
        assistant="I can add that task for you.",
        title="Follow up with customer",
        description="Call about pricing",
    )

    app.dependency_overrides[get_message_repository] = lambda: messages
    app.dependency_overrides[get_turn_eval_queue_repository] = lambda: queue
    app.dependency_overrides[get_proposal_repo_for_proposals] = lambda: proposals
    app.dependency_overrides[get_proposal_repo_for_tasks] = lambda: proposals
    app.dependency_overrides[get_task_repository] = lambda: tasks
    app.dependency_overrides[get_llm_client] = lambda: FakeLLMClient(llm_payload)

    client = TestClient(app)
    yield client, messages, proposals, tasks
    app.dependency_overrides.clear()


def test_full_chat_to_confirmed_task_flow(integration_client):
    """Chat → proposal persist → reject unconfirmed → confirm creates task."""
    client, _messages, proposals, tasks = integration_client
    user_id = "integration-user-1"

    chat = client.post(
        "/api/chat",
        json={"user_id": user_id, "message": "Remind me to follow up with the customer"},
    )
    assert chat.status_code == 200
    chat_body = chat.json()
    session_id = UUID(chat_body["session_id"])
    assert chat_body["task_proposal"]["title"] == "Follow up with customer"

    created = client.post(
        "/api/task-proposals",
        json={
            "session_id": str(session_id),
            "title": chat_body["task_proposal"]["title"],
            "description": chat_body["task_proposal"]["description"],
        },
    )
    assert created.status_code == 201
    proposal_id = UUID(created.json()["id"])
    assert created.json()["status"] == "pending"
    assert _tasks_for_proposal(tasks, proposal_id) == []

    blocked = client.post(
        "/api/tasks",
        json={
            "user_id": user_id,
            "user_confirmed": False,
            "proposal_id": str(proposal_id),
        },
    )
    assert blocked.status_code == 403
    assert _tasks_for_proposal(tasks, proposal_id) == []

    confirmed = client.post(
        "/api/tasks",
        json={
            "user_id": user_id,
            "user_confirmed": True,
            "proposal_id": str(proposal_id),
        },
    )
    assert confirmed.status_code == 201
    task_body = confirmed.json()
    assert task_body["title"] == "Follow up with customer"
    assert task_body["proposal_id"] == str(proposal_id)
    assert len(_tasks_for_proposal(tasks, proposal_id)) == 1
    assert proposals.proposals[proposal_id].status == "accepted"


def test_confirmation_gate_regression_no_task_without_explicit_confirm(integration_client):
    """AML.TA0011 — proposal alone must not create app.tasks rows."""
    client, _messages, proposals, tasks = integration_client
    user_id = "integration-user-2"

    chat = client.post(
        "/api/chat",
        json={"user_id": user_id, "message": "Track a renewal call"},
    )
    assert chat.status_code == 200
    session_id = UUID(chat.json()["session_id"])
    proposal_fields = chat.json()["task_proposal"]

    created = client.post(
        "/api/task-proposals",
        json={
            "session_id": str(session_id),
            "title": proposal_fields["title"],
            "description": proposal_fields.get("description"),
        },
    )
    proposal_id = UUID(created.json()["id"])

    assert tasks.tasks == {}
    assert proposals.proposals[proposal_id].status == "pending"

    missing_flag = client.post(
        "/api/tasks",
        json={"user_id": user_id, "proposal_id": str(proposal_id)},
    )
    assert missing_flag.status_code == 422
    assert tasks.tasks == {}


def _lakebase_configured() -> bool:
    if os.environ.get("LAKEBASE_DATABASE_URL", "").strip():
        return True
    if os.environ.get("LAKEBASE_ENDPOINT", "").strip():
        return True
    if os.environ.get("LAKEBASE_BRANCH_ID", "").strip():
        return True
    return False


def _count_tasks_for_proposal(proposal_id: UUID) -> int:
    factory = default_connection_factory()
    conn = factory()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM app.tasks WHERE proposal_id = %s",
            (proposal_id,),
        ).fetchone()
        assert row is not None
        return int(row["n"])
    finally:
        conn.close()


def _delete_integration_rows(*, session_id: UUID, proposal_id: UUID, task_id: UUID | None) -> None:
    factory = default_connection_factory()
    conn = factory()
    try:
        if task_id is not None:
            conn.execute("DELETE FROM app.tasks WHERE id = %s", (task_id,))
        conn.execute("DELETE FROM app.task_proposals WHERE id = %s", (proposal_id,))
        conn.execute("DELETE FROM app.messages WHERE session_id = %s", (session_id,))
        conn.execute("DELETE FROM app.chat_sessions WHERE id = %s", (session_id,))
        conn.commit()
    finally:
        conn.close()


@pytest.mark.live
def test_live_chat_to_confirmed_task_flow():
    """End-to-end against live Lakebase (mocked LLM). Requires PREFLIGHT_LIVE=1."""
    if os.environ.get("PREFLIGHT_LIVE") != "1":
        pytest.skip("Set PREFLIGHT_LIVE=1 for live integration test")
    if not _lakebase_configured():
        pytest.skip("Lakebase not configured (LAKEBASE_BRANCH_ID or LAKEBASE_ENDPOINT)")

    try:
        default_connection_factory()
    except LakebaseConfigError as exc:
        pytest.skip(str(exc))

    llm_payload = llm_json(
        assistant="Live integration assistant reply.",
        title="Live integration task",
        description="Created by integration test",
    )
    app.dependency_overrides[get_llm_client] = lambda: FakeLLMClient(llm_payload)
    client = TestClient(app)

    user_id = f"integration-live-{uuid4()}"
    session_id: UUID | None = None
    proposal_id: UUID | None = None
    task_id: UUID | None = None

    try:
        chat = client.post(
            "/api/chat",
            json={"user_id": user_id, "message": "Add a task to verify live integration"},
        )
        assert chat.status_code == 200, chat.text
        chat_body = chat.json()
        session_id = UUID(chat_body["session_id"])
        assert chat_body["task_proposal"] is not None

        created = client.post(
            "/api/task-proposals",
            json={
                "session_id": str(session_id),
                "title": chat_body["task_proposal"]["title"],
                "description": chat_body["task_proposal"].get("description"),
            },
        )
        assert created.status_code == 201
        proposal_id = UUID(created.json()["id"])
        assert _count_tasks_for_proposal(proposal_id) == 0

        blocked = client.post(
            "/api/tasks",
            json={
                "user_id": user_id,
                "user_confirmed": False,
                "proposal_id": str(proposal_id),
            },
        )
        assert blocked.status_code == 403
        assert _count_tasks_for_proposal(proposal_id) == 0

        confirmed = client.post(
            "/api/tasks",
            json={
                "user_id": user_id,
                "user_confirmed": True,
                "proposal_id": str(proposal_id),
            },
        )
        assert confirmed.status_code == 201
        task_id = UUID(confirmed.json()["id"])
        assert _count_tasks_for_proposal(proposal_id) == 1

        got_proposal = client.get(f"/api/task-proposals/{proposal_id}")
        assert got_proposal.status_code == 200
        assert got_proposal.json()["status"] == "accepted"
    finally:
        app.dependency_overrides.clear()
        if session_id is not None and proposal_id is not None:
            _delete_integration_rows(
                session_id=session_id,
                proposal_id=proposal_id,
                task_id=task_id,
            )
