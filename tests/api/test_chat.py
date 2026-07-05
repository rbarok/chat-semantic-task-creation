"""Chat API tests — mocked LLM and repository (no live Lakebase)."""

from __future__ import annotations

import inspect
import json
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from api.deps import get_llm_client, get_turn_eval_queue_repository
from api.deps import get_message_repository
from main import app
from tests.fakes import FakeLLMClient, FakeMessageRepository, FakeTurnEvalQueueRepository


@pytest.fixture
def fake_repo() -> FakeMessageRepository:
    return FakeMessageRepository()


@pytest.fixture
def fake_queue() -> FakeTurnEvalQueueRepository:
    return FakeTurnEvalQueueRepository()


@pytest.fixture
def client(fake_repo: FakeMessageRepository, fake_queue: FakeTurnEvalQueueRepository):
    llm_payload = json.dumps(
        {
            "assistant_message": "I can track that for you.",
            "task_proposal": {"title": "Follow up", "description": "Call the customer"},
        }
    )
    app.dependency_overrides[get_message_repository] = lambda: fake_repo
    app.dependency_overrides[get_turn_eval_queue_repository] = lambda: fake_queue
    app.dependency_overrides[get_llm_client] = lambda: FakeLLMClient(llm_payload)
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_post_chat_creates_session_and_persists_messages(client, fake_repo):
    response = client.post(
        "/api/chat",
        json={"user_id": "user-1", "message": "Remind me to call the customer"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["assistant_message"] == "I can track that for you."
    assert body["task_proposal"]["title"] == "Follow up"
    session_id = UUID(body["session_id"])
    assert session_id in fake_repo.sessions
    roles = [m.role for m in fake_repo.messages if m.session_id == session_id]
    assert roles == ["user", "assistant"]


def test_post_chat_enqueues_turn_for_async_eval(client, fake_queue):
    response = client.post(
        "/api/chat",
        json={"user_id": "user-1", "message": "Remind me to call the customer"},
    )
    assert response.status_code == 200
    assert len(fake_queue.enqueues) == 1
    enqueued = fake_queue.enqueues[0]
    assert enqueued["turn_index"] == 1
    assert enqueued["capture_proposed_task"] is True
    assert enqueued["capture_task_title"] == "Follow up"
    assert enqueued["capture_endpoint"] == "test-endpoint"


def test_post_chat_continues_existing_session(client, fake_repo):
    session_id = fake_repo.create_session("user-1")
    fake_repo.insert_message(session_id, "user", "Earlier message")
    fake_repo.insert_message(session_id, "assistant", "Earlier reply")

    response = client.post(
        "/api/chat",
        json={
            "user_id": "user-1",
            "message": "Next message",
            "session_id": str(session_id),
        },
    )
    assert response.status_code == 200
    assert response.json()["session_id"] == str(session_id)
    assert len([m for m in fake_repo.messages if m.session_id == session_id]) == 4


def test_post_chat_denies_other_users_session(client):
    first = client.post("/api/chat", json={"user_id": "owner", "message": "Hello"})
    session_id = first.json()["session_id"]
    hijack = client.post(
        "/api/chat",
        json={"user_id": "attacker", "message": "Hijack", "session_id": session_id},
    )
    assert hijack.status_code == 403


def test_get_session_messages(client):
    post = client.post("/api/chat", json={"user_id": "user-1", "message": "Hi"})
    session_id = post.json()["session_id"]
    response = client.get(f"/api/chat/sessions/{session_id}?user_id=user-1")
    assert response.status_code == 200
    body = response.json()
    assert len(body["messages"]) >= 2
    assert body["session_ref"]


def test_get_session_denies_other_user(client):
    post = client.post("/api/chat", json={"user_id": "owner", "message": "Hi"})
    session_id = post.json()["session_id"]
    response = client.get(f"/api/chat/sessions/{session_id}?user_id=other")
    assert response.status_code == 403


def test_chat_handler_has_no_task_persist():
    from api import chat as chat_module

    source = inspect.getsource(chat_module)
    lowered = source.lower()
    assert "insert into app.tasks" not in lowered
    assert "app.task_proposals" not in lowered
    assert "_run_turn_eval" not in source
    assert "log_chat_turn" not in source
    assert "background_tasks.add_task(_refresh_temperature_after_chat" in source
