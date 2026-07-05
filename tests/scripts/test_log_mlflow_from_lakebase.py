"""MLflow sidecar script tests — mocked Lakebase rows and MLflow."""

from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from llm.persist_policy import ROUTE_CONVERSATION_ANALYSIS, ROUTE_JUDGE_FAILED
from repositories.messages import ChatMessageRow
from repositories.turn_eval_events import TurnEvalEventRow
from repositories.turn_eval_queue import TurnEvalQueueRow
from repositories.turn_routing import TurnRoutingRow

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "log_mlflow_from_lakebase.py"
_NOTEBOOK = Path(__file__).resolve().parents[2] / "scripts" / "mlflow_eval_from_lakebase.py"
_spec = importlib.util.spec_from_file_location("mlflow_eval_from_lakebase", _NOTEBOOK)
assert _spec and _spec.loader
sidecar = importlib.util.module_from_spec(_spec)
import sys as _sys

_sys.modules[_spec.name] = sidecar
_spec.loader.exec_module(sidecar)

build_turn_eval_payload = sidecar.build_turn_eval_payload
process_queue_row = sidecar.process_queue_row
process_eval_event = sidecar.process_eval_event
REQUIRED_TURN_PARAM_KEYS = sidecar.REQUIRED_TURN_PARAM_KEYS


def _queue_row(**overrides) -> TurnEvalQueueRow:
    now = datetime.now(timezone.utc)
    session_id = overrides.pop("session_id", uuid4())
    user_message_id = overrides.pop("user_message_id", uuid4())
    assistant_message_id = overrides.pop("assistant_message_id", uuid4())
    base = TurnEvalQueueRow(
        id=uuid4(),
        session_id=session_id,
        user_message_id=user_message_id,
        assistant_message_id=assistant_message_id,
        turn_index=1,
        status="processing_mlflow",
        capture_proposed_task=True,
        capture_task_title="Follow up",
        capture_task_description="Call them tomorrow",
        capture_endpoint="capture-endpoint",
        capture_latency_ms=100.0,
        capture_prompt_tokens=10,
        capture_completion_tokens=5,
        judge_routing=ROUTE_CONVERSATION_ANALYSIS,
        mlflow_run_id=None,
        retry_count=0,
        error_message=None,
        judge_completed_at=now,
        mlflow_completed_at=None,
        created_at=now,
        updated_at=now,
    )
    for key, value in overrides.items():
        object.__setattr__(base, key, value)
    return base


def _routing_row(queue_row: TurnEvalQueueRow, **overrides) -> TurnRoutingRow:
    now = datetime.now(timezone.utc)
    base = TurnRoutingRow(
        id=uuid4(),
        session_id=queue_row.session_id,
        user_message_id=queue_row.user_message_id,
        assistant_message_id=queue_row.assistant_message_id,
        turn_index=queue_row.turn_index,
        capture_proposed_task=True,
        capture_task_title="Follow up",
        capture_task_description="Call them tomorrow",
        judge_assignable=True,
        judge_confidence=0.91,
        judge_sentiment="positive",
        judge_suggested_title="Follow up",
        judge_themes=["follow-up"],
        judge_rationale="Clear actionable task.",
        judge_endpoint="judge-endpoint",
        judge_latency_ms=55.0,
        capture_judge_agreement=True,
        judge_routing=ROUTE_CONVERSATION_ANALYSIS,
        user_action=None,
        authoritative_decision="pending",
        user_overrides_judge=None,
        analysis_id=uuid4(),
        mlflow_run_id=None,
        created_at=now,
        updated_at=now,
    )
    for key, value in overrides.items():
        object.__setattr__(base, key, value)
    return base


class _FakeMessageRepo:
    def __init__(self, messages: list[ChatMessageRow]) -> None:
        self.messages = messages

    def list_messages(self, session_id, *, limit=100):
        return self.messages


class _FakeRoutingRepo:
    def __init__(self, routing: TurnRoutingRow) -> None:
        self.routing = routing
        self.mlflow_ids: list[str] = []

    def get_by_session_user_message(self, *, session_id, user_message_id):
        return self.routing

    def set_mlflow_run_id(self, *, session_id, user_message_id, mlflow_run_id):
        self.mlflow_ids.append(mlflow_run_id)


class _FakeAnalysisRepo:
    def __init__(self) -> None:
        self.mlflow_ids: list[str] = []

    def set_mlflow_run_id(self, *, session_id, user_message_id, mlflow_run_id):
        self.mlflow_ids.append(mlflow_run_id)


class _FakeQueueRepo:
    def __init__(self) -> None:
        self.done: list[tuple] = []

    def mark_done(self, *, queue_id, mlflow_run_id):
        self.done.append((queue_id, mlflow_run_id))


def test_build_turn_eval_payload_has_required_param_keys():
    queue_row = _queue_row()
    routing_row = _routing_row(queue_row)
    params, artifact = build_turn_eval_payload(
        queue_row=queue_row,
        routing_row=routing_row,
        user_message="Please follow up tomorrow",
        assistant_message="Got it.",
    )
    assert REQUIRED_TURN_PARAM_KEYS.issubset(params.keys())
    assert "judge" in artifact
    assert artifact["judge"]["is_assignable_task"] is True


def test_build_turn_eval_payload_includes_user_precedence_fields():
    queue_row = _queue_row()
    routing_row = _routing_row(
        queue_row,
        user_action="accepted",
        authoritative_decision="user",
        user_overrides_judge=True,
    )
    params, _artifact = build_turn_eval_payload(
        queue_row=queue_row,
        routing_row=routing_row,
        user_message="Please follow up",
        assistant_message="Sure.",
    )
    assert params["user_action"] == "accepted"
    assert params["authoritative_decision"] == "user"
    assert params["user_overrides_judge"] == "true"


def test_build_turn_eval_payload_rejects_capture_only_when_judge_required():
    queue_row = _queue_row(judge_routing=ROUTE_CONVERSATION_ANALYSIS)
    routing_row = _routing_row(queue_row, judge_assignable=None, judge_rationale=None)
    try:
        build_turn_eval_payload(
            queue_row=queue_row,
            routing_row=routing_row,
            user_message="Hi",
            assistant_message="Hello",
        )
    except RuntimeError as exc:
        assert "requires judge fields" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")


def test_process_queue_row_logs_and_marks_done():
    queue_row = _queue_row()
    routing_row = _routing_row(queue_row)
    messages = [
        ChatMessageRow(
            queue_row.user_message_id,
            queue_row.session_id,
            "user",
            "Please follow up",
            datetime.now(timezone.utc),
        ),
        ChatMessageRow(
            queue_row.assistant_message_id,
            queue_row.session_id,
            "assistant",
            "Got it.",
            datetime.now(timezone.utc),
        ),
    ]
    logged: list[dict] = []

    def _fake_log_turn(**kwargs):
        logged.append(kwargs)
        return "run-sidecar-1"

    queue_repo = _FakeQueueRepo()
    analysis_repo = _FakeAnalysisRepo()
    routing_repo = _FakeRoutingRepo(routing_row)
    eval_config = type("Eval", (), {"mlflow_experiment_name": "/Shared/llm_task_chat_eval"})()

    run_id = process_queue_row(
        queue_row=queue_row,
        message_repo=_FakeMessageRepo(messages),
        routing_repo=routing_repo,
        analysis_repo=analysis_repo,
        queue_repo=queue_repo,
        eval_config=eval_config,
        log_turn=_fake_log_turn,
    )

    assert run_id == "run-sidecar-1"
    assert logged[0]["judge_routing_override"] == ROUTE_CONVERSATION_ANALYSIS
    assert logged[0]["judge"] is not None
    assert queue_repo.done[0][1] == "run-sidecar-1"
    assert routing_repo.mlflow_ids == ["run-sidecar-1"]
    assert analysis_repo.mlflow_ids == ["run-sidecar-1"]


def test_process_eval_event_task_confirmed():
    now = datetime.now(timezone.utc)
    event_row = TurnEvalEventRow(
        id=uuid4(),
        event_type="task_confirmed",
        status="processing",
        session_id=uuid4(),
        task_id=uuid4(),
        proposal_id=uuid4(),
        turn_routing_id=uuid4(),
        user_message_id=uuid4(),
        user_action="accepted",
        authoritative_decision="user",
        user_overrides_judge=True,
        mlflow_run_id=None,
        retry_count=0,
        error_message=None,
        created_at=now,
        updated_at=now,
    )
    logged: list[dict] = []
    marked: list[tuple] = []

    class _FakeEventsRepo:
        def mark_done(self, *, event_id, mlflow_run_id):
            marked.append((event_id, mlflow_run_id))

    def _fake_log_event(**kwargs):
        logged.append(kwargs)
        return "run-confirm-1"

    eval_config = type("Eval", (), {"mlflow_experiment_name": "/Shared/llm_task_chat_eval"})()
    run_id = process_eval_event(
        event_row=event_row,
        events_repo=_FakeEventsRepo(),
        eval_config=eval_config,
        log_event=_fake_log_event,
    )
    assert run_id == "run-confirm-1"
    assert logged[0]["event_type"] == "task_confirmed"
    assert logged[0]["authoritative_decision"] == "user"
    assert marked[0][1] == "run-confirm-1"


def test_run_once_dry_run(monkeypatch):
    claimed = [_queue_row()]
    monkeypatch.setattr(
        sidecar,
        "TurnEvalQueueRepository",
        lambda: type("Q", (), {"claim_pending_mlflow": lambda self, limit=1: claimed})(),
    )
    monkeypatch.setenv("MLFLOW_EXPERIMENT_ID", "1234567890123456")

    count = sidecar.run_once(limit=1, dry_run=True)
    assert count == 1
