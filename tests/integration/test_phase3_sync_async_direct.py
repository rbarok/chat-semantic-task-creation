"""Phase 3 integration — sync enqueue → judge worker → MLflow sidecar → Direct lane (T54)."""

from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timezone
from types import SimpleNamespace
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
from llm.judge_parser import JudgeResult
from llm.persist_policy import ROUTE_CONVERSATION_ANALYSIS, ROUTE_MESSAGES_ONLY
from main import app
from repositories.messages import ChatMessageRow, MessageRepository
from repositories.task_proposals import TaskProposalRepository, TaskProposalRow
from repositories.tasks import TaskRepository, TaskRow
from repositories.turn_eval_events import TurnEvalEventRow
from repositories.turn_eval_queue import TurnEvalQueueRow
from pathlib import Path

from repositories.turn_routing import TurnRoutingRow
from tests.fakes import FakeLLMClient

_ROOT = Path(__file__).resolve().parents[2]

_judge_worker_spec = importlib.util.spec_from_file_location("run_judge_worker", _ROOT / "scripts" / "run_judge_worker.py")
assert _judge_worker_spec and _judge_worker_spec.loader
judge_worker = importlib.util.module_from_spec(_judge_worker_spec)
import sys as _sys

_sys.modules[_judge_worker_spec.name] = judge_worker
_judge_worker_spec.loader.exec_module(judge_worker)

_sidecar_spec = importlib.util.spec_from_file_location(
    "mlflow_eval_from_lakebase",
    _ROOT / "scripts" / "mlflow_eval_from_lakebase.py",
)
assert _sidecar_spec and _sidecar_spec.loader
sidecar = importlib.util.module_from_spec(_sidecar_spec)
_sys.modules[_sidecar_spec.name] = sidecar
_sidecar_spec.loader.exec_module(sidecar)

REQUIRED_TURN_PARAM_KEYS = sidecar.REQUIRED_TURN_PARAM_KEYS


def _capture_json(*, assistant: str, title: str) -> str:
    return json.dumps(
        {
            "assistant_message": assistant,
            "task_proposal": {"title": title, "description": "Phase 3 integration"},
        }
    )


def _judge_json(*, assignable: bool) -> str:
    return json.dumps(
        {
            "is_assignable_task": assignable,
            "confidence": 0.88,
            "sentiment_polarity": "neutral",
            "themes": ["follow-up"],
            "rationale": "Phase 3 judge rationale.",
            "suggested_title": "Follow up",
        }
    )


class InMemoryPhase3Store:
    """Shared Lakebase-shaped store for sync → judge → sidecar → direct lane."""

    def __init__(self) -> None:
        self.sessions: dict[UUID, dict] = {}
        self.messages: list[ChatMessageRow] = []
        self.queue_rows: dict[tuple[UUID, UUID], TurnEvalQueueRow] = {}
        self.routing_rows: dict[tuple[UUID, UUID], TurnRoutingRow] = {}
        self.analysis_rows: list[dict] = []
        self.events: list[TurnEvalEventRow] = []
        self.proposals: dict[UUID, TaskProposalRow] = {}
        self.tasks: dict[UUID, TaskRow] = {}
        self.mlflow_turn_logs: list[dict] = []
        self.mlflow_event_logs: list[dict] = []

    def create_session(self, user_id: str, title: str | None = None) -> UUID:
        session_id = uuid4()
        self.sessions[session_id] = {"user_id": user_id, "title": title}
        return session_id

    def touch_session(self, session_id: UUID) -> None:
        if session_id not in self.sessions:
            raise KeyError(session_id)

    def insert_message(self, session_id: UUID, role: str, content: str) -> UUID:
        message_id = uuid4()
        self.messages.append(
            ChatMessageRow(
                id=message_id,
                session_id=session_id,
                role=role,
                content=content,
                created_at=datetime.now(timezone.utc),
            )
        )
        return message_id

    def list_messages(self, session_id: UUID, *, limit: int = 100) -> list[ChatMessageRow]:
        return [m for m in self.messages if m.session_id == session_id][:limit]

    def get_session_user_id(self, session_id: UUID) -> str | None:
        session = self.sessions.get(session_id)
        if session is None:
            return None
        return session.get("user_id")

    def enqueue_turn(self, **kwargs) -> TurnEvalQueueRow:
        now = datetime.now(timezone.utc)
        session_id = kwargs["session_id"]
        user_message_id = kwargs["user_message_id"]
        row = TurnEvalQueueRow(
            id=uuid4(),
            session_id=session_id,
            user_message_id=user_message_id,
            assistant_message_id=kwargs["assistant_message_id"],
            turn_index=kwargs["turn_index"],
            status="pending_judge",
            capture_proposed_task=kwargs.get("capture_proposed_task", False),
            capture_task_title=kwargs.get("capture_task_title"),
            capture_task_description=kwargs.get("capture_task_description"),
            capture_endpoint=kwargs.get("capture_endpoint"),
            capture_latency_ms=kwargs.get("capture_latency_ms"),
            capture_prompt_tokens=kwargs.get("capture_prompt_tokens"),
            capture_completion_tokens=kwargs.get("capture_completion_tokens"),
            judge_routing=None,
            mlflow_run_id=None,
            retry_count=0,
            error_message=None,
            judge_completed_at=None,
            mlflow_completed_at=None,
            created_at=now,
            updated_at=now,
        )
        self.queue_rows[(session_id, user_message_id)] = row
        return row

    def claim_pending_judge(self, *, limit: int = 1) -> list[TurnEvalQueueRow]:
        claimed = [
            row
            for row in self.queue_rows.values()
            if row.status == "pending_judge"
        ][:limit]
        for row in claimed:
            object.__setattr__(row, "status", "processing_judge")
        return claimed

    def mark_pending_mlflow(self, *, queue_id: UUID, judge_routing: str) -> None:
        for row in self.queue_rows.values():
            if row.id == queue_id:
                object.__setattr__(row, "status", "pending_mlflow")
                object.__setattr__(row, "judge_routing", judge_routing)
                return

    def claim_pending_mlflow(self, *, limit: int = 1) -> list[TurnEvalQueueRow]:
        claimed = [
            row for row in self.queue_rows.values() if row.status == "pending_mlflow"
        ][:limit]
        for row in claimed:
            object.__setattr__(row, "status", "processing_mlflow")
        return claimed

    def mark_done(self, *, queue_id: UUID, mlflow_run_id: str) -> None:
        for row in self.queue_rows.values():
            if row.id == queue_id:
                object.__setattr__(row, "status", "done")
                object.__setattr__(row, "mlflow_run_id", mlflow_run_id)
                return

    def mark_failed(self, *, queue_id: UUID, error_message: str, increment_retry: bool = True) -> None:
        for row in self.queue_rows.values():
            if row.id == queue_id:
                object.__setattr__(row, "status", "failed")
                object.__setattr__(row, "error_message", error_message)
                return

    def get_by_session_user_message(self, *, session_id: UUID, user_message_id: UUID):
        return self.queue_rows.get((session_id, user_message_id))

    def requeue_for_mlflow(self, *, queue_id: UUID) -> None:
        for row in self.queue_rows.values():
            if row.id == queue_id and row.status == "done":
                object.__setattr__(row, "status", "pending_mlflow")
                object.__setattr__(row, "mlflow_run_id", None)
                return

    def upsert_from_judge(self, **kwargs) -> TurnRoutingRow:
        now = datetime.now(timezone.utc)
        key = (kwargs["session_id"], kwargs["user_message_id"])
        judge_result: JudgeResult = kwargs["judge_result"]
        row = TurnRoutingRow(
            id=self.routing_rows[key].id if key in self.routing_rows else uuid4(),
            session_id=kwargs["session_id"],
            user_message_id=kwargs["user_message_id"],
            assistant_message_id=kwargs["assistant_message_id"],
            turn_index=kwargs["turn_index"],
            capture_proposed_task=kwargs["capture_proposed_task"],
            capture_task_title=kwargs["capture_task_title"],
            capture_task_description=kwargs["capture_task_description"],
            judge_assignable=judge_result.is_assignable_task,
            judge_confidence=judge_result.confidence,
            judge_sentiment=judge_result.sentiment_polarity,
            judge_suggested_title=judge_result.suggested_title,
            judge_themes=list(judge_result.themes),
            judge_rationale=judge_result.rationale,
            judge_endpoint=kwargs.get("judge_endpoint"),
            judge_latency_ms=kwargs.get("judge_latency_ms"),
            capture_judge_agreement=kwargs["capture_proposed_task"] == judge_result.is_assignable_task,
            judge_routing=kwargs["judge_routing"],
            user_action=None,
            authoritative_decision="pending",
            user_overrides_judge=None,
            analysis_id=kwargs.get("analysis_id"),
            mlflow_run_id=None,
            created_at=now,
            updated_at=now,
        )
        self.routing_rows[key] = row
        return row

    def get_routing(self, *, session_id: UUID, user_message_id: UUID) -> TurnRoutingRow | None:
        return self.routing_rows.get((session_id, user_message_id))

    def get_by_assistant_message(self, *, session_id: UUID, assistant_message_id: UUID):
        for row in self.routing_rows.values():
            if row.session_id == session_id and row.assistant_message_id == assistant_message_id:
                return row
        return None

    def get_latest_unresolved(self, *, session_id: UUID):
        for row in reversed(list(self.routing_rows.values())):
            if row.session_id == session_id and row.user_action is None:
                return row
        return None

    def patch_user_action(self, *, session_id: UUID, user_message_id: UUID, user_action: str):
        row = self.routing_rows.get((session_id, user_message_id))
        if row is None:
            return None
        overrides = None
        if row.judge_assignable is not None and user_action in ("accepted", "rejected"):
            if user_action == "accepted":
                overrides = not row.judge_assignable
            else:
                overrides = row.judge_assignable
        updated = TurnRoutingRow(
            **{
                **row.__dict__,
                "user_action": user_action,
                "authoritative_decision": "user",
                "user_overrides_judge": overrides,
            }
        )
        self.routing_rows[(session_id, user_message_id)] = updated
        return updated

    def set_routing_mlflow_run_id(
        self, *, session_id: UUID, user_message_id: UUID, mlflow_run_id: str
    ) -> None:
        row = self.routing_rows.get((session_id, user_message_id))
        if row is None:
            return
        self.routing_rows[(session_id, user_message_id)] = TurnRoutingRow(
            **{**row.__dict__, "mlflow_run_id": mlflow_run_id}
        )

    def insert_flagged_turn(self, **kwargs):
        analysis_id = uuid4()
        self.analysis_rows.append({"id": analysis_id, **kwargs})
        return SimpleNamespace(id=analysis_id)

    def set_analysis_mlflow(self, *, session_id: UUID, user_message_id: UUID, mlflow_run_id: str) -> None:
        for row in self.analysis_rows:
            if row.get("session_id") == session_id and row.get("user_message_id") == user_message_id:
                row["mlflow_run_id"] = mlflow_run_id

    set_mlflow_run_id = set_analysis_mlflow

    def insert_event(self, **kwargs) -> TurnEvalEventRow:
        now = datetime.now(timezone.utc)
        event = TurnEvalEventRow(
            id=uuid4(),
            event_type=kwargs["event_type"],
            status="pending",
            session_id=kwargs["session_id"],
            task_id=kwargs.get("task_id"),
            proposal_id=kwargs.get("proposal_id"),
            turn_routing_id=kwargs.get("turn_routing_id"),
            user_message_id=kwargs.get("user_message_id"),
            user_action=kwargs.get("user_action"),
            authoritative_decision=kwargs.get("authoritative_decision", "user"),
            user_overrides_judge=kwargs.get("user_overrides_judge"),
            mlflow_run_id=None,
            retry_count=0,
            error_message=None,
            created_at=now,
            updated_at=now,
        )
        self.events.append(event)
        return event

    def claim_pending_events(self, *, limit: int = 1, event_types=()):
        claimed = [e for e in self.events if e.status == "pending" and e.event_type in event_types][:limit]
        for event in claimed:
            object.__setattr__(event, "status", "processing")
        return claimed

    def mark_event_done(self, *, event_id: UUID, mlflow_run_id: str) -> None:
        for event in self.events:
            if event.id == event_id:
                object.__setattr__(event, "status", "done")
                object.__setattr__(event, "mlflow_run_id", mlflow_run_id)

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

    def get_proposal(self, proposal_id: UUID):
        return self.proposals.get(proposal_id)

    def update_status(self, proposal_id: UUID, status: str):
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

    def create_task(self, *, user_id, title, description=None, proposal_id=None):
        task_id = uuid4()
        now = datetime.now(timezone.utc)
        row = TaskRow(
            id=task_id,
            user_id=user_id,
            title=title,
            description=description,
            status="open",
            proposal_id=proposal_id,
            confirmed_at=now,
            created_at=now,
            updated_at=now,
        )
        self.tasks[task_id] = row
        return row


class _QueueRepoAdapter:
    def __init__(self, store: InMemoryPhase3Store) -> None:
        self._store = store

    def __getattr__(self, name: str):
        return getattr(self._store, name)

    def get_by_session_user_message(self, *, session_id: UUID, user_message_id: UUID):
        return self._store.queue_rows.get((session_id, user_message_id))


class _RoutingRepoAdapter:
    def __init__(self, store: InMemoryPhase3Store) -> None:
        self._store = store

    def __getattr__(self, name: str):
        return getattr(self._store, name)

    def get_by_session_user_message(self, *, session_id: UUID, user_message_id: UUID):
        return self._store.routing_rows.get((session_id, user_message_id))

    def set_mlflow_run_id(self, *, session_id: UUID, user_message_id: UUID, mlflow_run_id: str) -> None:
        self._store.set_routing_mlflow_run_id(
            session_id=session_id,
            user_message_id=user_message_id,
            mlflow_run_id=mlflow_run_id,
        )


@pytest.fixture
def phase3_store(monkeypatch):
    store = InMemoryPhase3Store()
    eval_config = type("Eval", (), {"judge_enabled": True, "mlflow_experiment_name": "/Shared/test"})()

    class EventsRepo:
        def insert_event(self, **kwargs):
            return store.insert_event(**kwargs)

        def claim_pending(self, **kwargs):
            return store.claim_pending_events(**kwargs)

        def mark_done(self, *, event_id, mlflow_run_id):
            store.mark_event_done(event_id=event_id, mlflow_run_id=mlflow_run_id)

    monkeypatch.setattr(
        "repositories.turn_eval_events.TurnEvalEventsRepository",
        lambda: EventsRepo(),
    )
    monkeypatch.setattr("repositories.turn_eval_events.TurnRoutingRepository", lambda: _RoutingRepoAdapter(store))
    monkeypatch.setattr("repositories.turn_eval_events.TurnEvalQueueRepository", lambda: _QueueRepoAdapter(store))

    app.dependency_overrides[get_message_repository] = lambda: store
    app.dependency_overrides[get_turn_eval_queue_repository] = lambda: store
    app.dependency_overrides[get_llm_client] = lambda: FakeLLMClient(
        _capture_json(assistant="Sure.", title="Follow up"),
        endpoint_name="capture-endpoint",
    )
    app.dependency_overrides[get_proposal_repo_for_proposals] = lambda: store
    app.dependency_overrides[get_proposal_repo_for_tasks] = lambda: store
    app.dependency_overrides[get_task_repository] = lambda: store

    client = TestClient(app)
    yield client, store, eval_config
    app.dependency_overrides.clear()


def _run_judge(store: InMemoryPhase3Store, *, assignable: bool) -> TurnEvalQueueRow:
    queue_row = next(row for row in store.queue_rows.values())
    object.__setattr__(queue_row, "status", "processing_judge")
    judge_client = FakeLLMClient(_judge_json(assignable=assignable), endpoint_name="judge-endpoint")
    judge_worker.process_queue_row(
        queue_row=queue_row,
        message_repo=store,
        routing_repo=store,
        analysis_repo=store,
        queue_repo=_QueueRepoAdapter(store),
        judge_client=judge_client,
        eval_config=type("Eval", (), {"judge_enabled": True})(),
    )
    return queue_row


def _run_sidecar(store: InMemoryPhase3Store, eval_config) -> str:
    queue_row = next(row for row in store.queue_rows.values() if row.status == "pending_mlflow")

    def fake_log_turn(**kwargs):
        params, artifact = sidecar.build_turn_eval_payload(
            queue_row=queue_row,
            routing_row=store.get_routing(
                session_id=queue_row.session_id,
                user_message_id=queue_row.user_message_id,
            ),
            user_message=kwargs["user_message"],
            assistant_message=kwargs["assistant_message"],
        )
        store.mlflow_turn_logs.append({"params": params, "artifact": artifact, "kwargs": kwargs})
        return "run-phase3-turn"

    run_id = sidecar.process_queue_row(
        queue_row=queue_row,
        message_repo=store,
        routing_repo=_RoutingRepoAdapter(store),
        analysis_repo=store,
        queue_repo=_QueueRepoAdapter(store),
        eval_config=eval_config,
        log_turn=fake_log_turn,
    )
    assert run_id == "run-phase3-turn"
    return run_id


def test_phase3_sync_enqueues_only_no_in_app_judge(phase3_store):
    client, store, _eval = phase3_store
    chat = client.post("/api/chat", json={"user_id": "p3-user", "message": "Remind me to call"})
    assert chat.status_code == 200
    assert len(store.queue_rows) == 1
    queue_row = next(iter(store.queue_rows.values()))
    assert queue_row.status == "pending_judge"
    assert store.routing_rows == {}
    assert store.tasks == {}


def test_phase3_judge_then_sidecar_required_params(phase3_store):
    client, store, eval_config = phase3_store
    client.post("/api/chat", json={"user_id": "p3-user", "message": "Remind me to call"})
    queue_row = _run_judge(store, assignable=True)
    assert queue_row.status == "pending_mlflow"
    routing = store.get_routing(
        session_id=queue_row.session_id,
        user_message_id=queue_row.user_message_id,
    )
    assert routing is not None
    assert routing.judge_assignable is True

    _run_sidecar(store, eval_config)
    params = store.mlflow_turn_logs[0]["params"]
    assert REQUIRED_TURN_PARAM_KEYS.issubset(params.keys())
    assert params["judge_assignable"] == "true"
    assert params["judge_routing"] == ROUTE_CONVERSATION_ANALYSIS
    assert "judge" in store.mlflow_turn_logs[0]["artifact"]
    assert queue_row.status == "done"


@pytest.mark.direct_lane
def test_phase3_user_accept_overrides_judge_disagree(phase3_store):
    client, store, eval_config = phase3_store
    chat = client.post("/api/chat", json={"user_id": "p3-user", "message": "Track renewal"})
    session_id = UUID(chat.json()["session_id"])
    queue_row = _run_judge(store, assignable=False)
    assert queue_row.judge_routing == ROUTE_MESSAGES_ONLY
    _run_sidecar(store, eval_config)

    proposal = client.post(
        "/api/task-proposals",
        json={
            "session_id": str(session_id),
            "title": chat.json()["task_proposal"]["title"],
        },
    ).json()
    task = client.post(
        "/api/tasks",
        json={
            "user_id": "p3-user",
            "user_confirmed": True,
            "proposal_id": proposal["id"],
        },
    )
    assert task.status_code == 201
    assert len(store.tasks) == 1
    routing = store.get_routing(session_id=session_id, user_message_id=queue_row.user_message_id)
    assert routing.user_action == "accepted"
    assert routing.authoritative_decision == "user"
    assert routing.user_overrides_judge is True
    assert any(e.event_type == "task_confirmed" for e in store.events)


@pytest.mark.direct_lane
def test_phase3_user_reject_when_judge_assignable(phase3_store):
    client, store, eval_config = phase3_store
    chat = client.post("/api/chat", json={"user_id": "p3-user", "message": "Schedule demo"})
    session_id = UUID(chat.json()["session_id"])
    queue_row = _run_judge(store, assignable=True)
    _run_sidecar(store, eval_config)

    proposal = client.post(
        "/api/task-proposals",
        json={
            "session_id": str(session_id),
            "title": chat.json()["task_proposal"]["title"],
        },
    ).json()
    rejected = client.patch(
        f"/api/task-proposals/{proposal['id']}",
        json={"status": "rejected"},
    )
    assert rejected.status_code == 200
    assert store.tasks == {}
    routing = store.get_routing(session_id=session_id, user_message_id=queue_row.user_message_id)
    assert routing.user_action == "rejected"
    assert routing.user_overrides_judge is True


@pytest.mark.direct_lane
def test_phase3_confirm_event_mlflow_path(phase3_store):
    client, store, eval_config = phase3_store
    chat = client.post("/api/chat", json={"user_id": "p3-user", "message": "Book meeting"})
    session_id = UUID(chat.json()["session_id"])
    _run_judge(store, assignable=True)
    _run_sidecar(store, eval_config)

    proposal = client.post(
        "/api/task-proposals",
        json={"session_id": str(session_id), "title": "Book meeting"},
    ).json()
    client.post(
        "/api/tasks",
        json={"user_id": "p3-user", "user_confirmed": True, "proposal_id": proposal["id"]},
    )
    event = next(e for e in store.events if e.event_type == "task_confirmed")

    def fake_log_event(**kwargs):
        store.mlflow_event_logs.append(kwargs)
        return "run-confirm-p3"

    class _EventsRepo:
        def mark_done(self, *, event_id, mlflow_run_id):
            store.mark_event_done(event_id=event_id, mlflow_run_id=mlflow_run_id)

    sidecar.process_eval_event(
        event_row=event,
        events_repo=_EventsRepo(),
        eval_config=eval_config,
        log_event=fake_log_event,
    )
    assert store.mlflow_event_logs[0]["authoritative_decision"] == "user"
    assert event.status == "done"
    assert event.mlflow_run_id == "run-confirm-p3"


def test_phase3_zero_tasks_without_confirm(phase3_store):
    client, store, _eval = phase3_store
    chat = client.post("/api/chat", json={"user_id": "p3-user", "message": "Do something"})
    session_id = UUID(chat.json()["session_id"])
    _run_judge(store, assignable=True)

    proposal = client.post(
        "/api/task-proposals",
        json={"session_id": str(session_id), "title": "Do something"},
    ).json()
    blocked = client.post(
        "/api/tasks",
        json={"user_id": "p3-user", "user_confirmed": False, "proposal_id": proposal["id"]},
    )
    assert blocked.status_code == 403
    assert store.tasks == {}
