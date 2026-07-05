"""Phase 2/3 integration — leadership API, confirm gate; chat sync lane enqueues eval (T40/T44)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from api.deps import (
    get_conversation_analysis_repository as get_leadership_repo,
    get_llm_client,
    get_message_repository,
    get_task_proposal_repository as get_proposal_repo_for_proposals,
    get_task_proposal_repository as get_proposal_repo_for_tasks,
    get_task_repository,
    get_turn_eval_queue_repository,
)
from llm.judge_parser import JudgeResult
from main import app
from repositories.conversation_analysis import ConversationAnalysisRow
from tests.fakes import (
    FakeLLMClient,
    FakeMessageRepository,
    FakeTaskProposalRepository,
    FakeTaskRepository,
    FakeTurnEvalQueueRepository,
)


def _capture_json(*, assistant: str, title: str) -> str:
    return json.dumps(
        {
            "assistant_message": assistant,
            "task_proposal": {"title": title, "description": "Phase 2 integration"},
        }
    )


class Phase2AnalysisRepository:
    """In-memory analysis store for leadership list (populated by judge worker in prod)."""

    def __init__(self) -> None:
        self.rows: list[ConversationAnalysisRow] = []

    def list_flagged_turns(self, *, limit: int = 50, offset: int = 0):
        ordered = sorted(self.rows, key=lambda r: r.created_at, reverse=True)
        page = ordered[offset : offset + limit]
        return page, len(self.rows)


def _seed_analysis(
    analysis: Phase2AnalysisRepository,
    *,
    session_id: UUID,
    user_message: str,
) -> None:
    now = datetime.now(timezone.utc)
    judge = JudgeResult(
        is_assignable_task=True,
        confidence=0.91,
        sentiment_polarity="neutral",
        themes=["follow-up"],
        rationale="Integration test judge rationale.",
        suggested_title="Review pipeline",
    )
    analysis.rows.append(
        ConversationAnalysisRow(
            id=uuid4(),
            session_id=session_id,
            user_message_id=uuid4(),
            assistant_message_id=uuid4(),
            user_content=user_message,
            assistant_content="I can track that.",
            is_assignable_task=judge.is_assignable_task,
            confidence=judge.confidence,
            sentiment_polarity=judge.sentiment_polarity,
            themes=judge.themes,
            rationale=judge.rationale,
            suggested_title=judge.suggested_title,
            mlflow_run_id="mlflow-run-t40",
            created_at=now,
        )
    )


@pytest.fixture
def phase2_client(monkeypatch):
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "phase2-leader")
    messages = FakeMessageRepository()
    analysis = Phase2AnalysisRepository()
    queue = FakeTurnEvalQueueRepository()
    proposals = FakeTaskProposalRepository()
    tasks = FakeTaskRepository()

    app.dependency_overrides[get_message_repository] = lambda: messages
    app.dependency_overrides[get_turn_eval_queue_repository] = lambda: queue
    app.dependency_overrides[get_leadership_repo] = lambda: analysis
    app.dependency_overrides[get_llm_client] = lambda: FakeLLMClient(
        _capture_json(assistant="I can track that.", title="Review pipeline"),
        endpoint_name="capture-endpoint",
    )
    app.dependency_overrides[get_proposal_repo_for_proposals] = lambda: proposals
    app.dependency_overrides[get_proposal_repo_for_tasks] = lambda: proposals
    app.dependency_overrides[get_task_repository] = lambda: tasks

    client = TestClient(app)
    yield client, messages, analysis, queue, proposals, tasks
    app.dependency_overrides.clear()


def test_phase2_chat_enqueues_eval_and_leadership_reads_seeded_analysis(phase2_client):
    """Sync chat enqueues async eval; leadership API reads worker-persisted analysis."""
    client, _messages, analysis, queue, _proposals, tasks = phase2_client
    user_message = "T40 integration: remind me to review Q3 pipeline"

    chat = client.post(
        "/api/chat",
        json={"user_id": "chat-user-t40", "message": user_message},
    )

    assert chat.status_code == 200
    chat_body = chat.json()
    assert chat_body["task_proposal"]["title"] == "Review pipeline"
    assert len(queue.enqueues) == 1
    assert queue.enqueues[0]["capture_proposed_task"] is True
    assert analysis.rows == []

    session_id = UUID(chat_body["session_id"])
    _seed_analysis(analysis, session_id=session_id, user_message=user_message)

    leadership = client.get(
        "/api/conversation-analysis",
        headers={"X-Leadership-User-Id": "phase2-leader"},
    )
    assert leadership.status_code == 200
    body = leadership.json()
    assert body["total"] == 1
    assert body["items"][0]["user_preview"] == user_message
    assert body["items"][0]["suggested_title"] == "Review pipeline"
    assert tasks.tasks == {}


def test_phase2_confirmation_gate_no_tasks_without_confirm(phase2_client):
    """AML.TA0011 — enqueued eval must not create app.tasks rows."""
    client, _messages, _analysis, queue, proposals, tasks = phase2_client

    chat = client.post(
        "/api/chat",
        json={"user_id": "gate-user-t40", "message": "Track renewal call"},
    )
    assert chat.status_code == 200
    assert len(queue.enqueues) == 1

    session_id = UUID(chat.json()["session_id"])
    proposal = chat.json()["task_proposal"]
    created = client.post(
        "/api/task-proposals",
        json={
            "session_id": str(session_id),
            "title": proposal["title"],
            "description": proposal.get("description"),
        },
    )
    assert created.status_code == 201
    proposal_id = UUID(created.json()["id"])

    assert tasks.tasks == {}
    blocked = client.post(
        "/api/tasks",
        json={
            "user_id": "gate-user-t40",
            "user_confirmed": False,
            "proposal_id": str(proposal_id),
        },
    )
    assert blocked.status_code == 403
    assert tasks.tasks == {}
    assert proposals.proposals[proposal_id].status == "pending"


def test_phase2_sync_lane_does_not_persist_analysis_in_chat(phase2_client):
    client, _messages, analysis, queue, _proposals, tasks = phase2_client

    chat = client.post(
        "/api/chat",
        json={"user_id": "chat-user-t40", "message": "Hello there"},
    )

    assert chat.status_code == 200
    assert len(queue.enqueues) == 1
    assert queue.enqueues[0]["capture_proposed_task"] is True
    assert analysis.rows == []
    assert tasks.tasks == {}

    leadership = client.get(
        "/api/conversation-analysis",
        headers={"X-Leadership-User-Id": "phase2-leader"},
    )
    assert leadership.status_code == 200
    assert leadership.json()["total"] == 0
