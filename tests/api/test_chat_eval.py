"""Chat sync lane tests — enqueue only; no in-app judge or MLflow (Phase 3 T44)."""

from __future__ import annotations

import inspect
import json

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
    app.dependency_overrides[get_message_repository] = lambda: fake_repo
    app.dependency_overrides[get_turn_eval_queue_repository] = lambda: fake_queue
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_sync_lane_enqueues_when_task_proposal(client, fake_queue):
    app.dependency_overrides[get_llm_client] = lambda: FakeLLMClient(
        json.dumps(
            {
                "assistant_message": "Sure.",
                "task_proposal": {"title": "Follow up"},
            }
        )
    )
    response = client.post(
        "/api/chat",
        json={"user_id": "user-1", "message": "Remind me to call"},
    )
    assert response.status_code == 200
    assert fake_queue.enqueues[0]["capture_proposed_task"] is True


def test_sync_lane_enqueues_when_no_task_proposal(client, fake_queue):
    app.dependency_overrides[get_llm_client] = lambda: FakeLLMClient(
        json.dumps({"assistant_message": "Hello!", "task_proposal": None})
    )
    response = client.post(
        "/api/chat",
        json={"user_id": "user-1", "message": "Hi there"},
    )
    assert response.status_code == 200
    assert fake_queue.enqueues[0]["capture_proposed_task"] is False


def test_chat_handler_has_no_in_app_eval():
    from api import chat as chat_module

    source = inspect.getsource(chat_module)
    lowered = source.lower()
    assert "conversation_analysis" not in lowered
    assert "log_chat_turn" not in source
    assert "parse_judge_response" not in source
    assert "background_tasks.add_task(_refresh_temperature_after_chat" in source
