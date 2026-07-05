"""Judge worker script tests."""

from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from llm.persist_policy import ROUTE_CONVERSATION_ANALYSIS, ROUTE_MESSAGES_ONLY
from repositories.messages import ChatMessageRow
from repositories.turn_eval_queue import TurnEvalQueueRow

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _ROOT / "scripts" / "run_judge_worker.py"
_spec = importlib.util.spec_from_file_location("run_judge_worker", _SCRIPT)
assert _spec and _spec.loader
judge_worker = importlib.util.module_from_spec(_spec)
import sys as _sys

_sys.modules[_spec.name] = judge_worker
_spec.loader.exec_module(judge_worker)

_turn_spec = importlib.util.spec_from_file_location("turn_utils", _ROOT / "scripts" / "turn_utils.py")
assert _turn_spec and _turn_spec.loader
turn_utils = importlib.util.module_from_spec(_turn_spec)
_turn_spec.loader.exec_module(turn_utils)

process_queue_row = judge_worker.process_queue_row
history_before_turn = turn_utils.history_before_turn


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
        turn_index=0,
        status="processing_judge",
        capture_proposed_task=True,
        capture_task_title="Follow up",
        capture_task_description=None,
        capture_endpoint="capture-endpoint",
        capture_latency_ms=100.0,
        capture_prompt_tokens=1,
        capture_completion_tokens=2,
        judge_routing=None,
        mlflow_run_id=None,
        retry_count=0,
        error_message=None,
        judge_completed_at=None,
        mlflow_completed_at=None,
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


class _FakeJudgeClient:
    def __init__(self, judge_json: str) -> None:
        self.config = type("Cfg", (), {"endpoint_name": "judge-endpoint"})()
        self._judge_json = judge_json

    def chat_completion(self, messages):
        return {
            "choices": [{"message": {"content": self._judge_json}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 4},
        }


class _FakeRoutingRepo:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def upsert_from_judge(self, **kwargs):
        self.calls.append(kwargs)


class _FakeAnalysisRepo:
    def __init__(self) -> None:
        self.inserts: list[dict] = []

    def insert_flagged_turn(self, **kwargs):
        self.inserts.append(kwargs)
        return type("Row", (), {"id": uuid4()})()


class _FakeQueueRepo:
    def __init__(self) -> None:
        self.pending: list[tuple] = []

    def mark_pending_mlflow(self, *, queue_id, judge_routing):
        self.pending.append((queue_id, judge_routing))


def test_history_before_turn_excludes_current_user_message():
    session_id = uuid4()
    user_id = uuid4()
    messages = [
        ChatMessageRow(uuid4(), session_id, "user", "Earlier", datetime.now(timezone.utc)),
        ChatMessageRow(uuid4(), session_id, "assistant", "Reply", datetime.now(timezone.utc)),
        ChatMessageRow(user_id, session_id, "user", "Current", datetime.now(timezone.utc)),
    ]
    history = history_before_turn(messages, user_message_id=user_id)
    assert history == [
        {"role": "user", "content": "Earlier"},
        {"role": "assistant", "content": "Reply"},
    ]


def test_process_queue_row_runs_judge_and_marks_pending_mlflow():
    session_id = uuid4()
    user_message_id = uuid4()
    assistant_message_id = uuid4()
    queue_row = _queue_row(
        session_id=session_id,
        user_message_id=user_message_id,
        assistant_message_id=assistant_message_id,
    )
    messages = [
        ChatMessageRow(user_message_id, session_id, "user", "Remind me", datetime.now(timezone.utc)),
        ChatMessageRow(
            assistant_message_id, session_id, "assistant", "Sure", datetime.now(timezone.utc)
        ),
    ]
    judge_json = (
        '{"is_assignable_task": true, "confidence": 0.9, "sentiment_polarity": "neutral", '
        '"themes": ["follow-up"], "rationale": "Actionable.", "suggested_title": "Follow up"}'
    )
    routing_repo = _FakeRoutingRepo()
    analysis_repo = _FakeAnalysisRepo()
    queue_repo = _FakeQueueRepo()
    eval_config = type("Eval", (), {"judge_enabled": True})()

    process_queue_row(
        queue_row=queue_row,
        message_repo=_FakeMessageRepo(messages),
        routing_repo=routing_repo,
        analysis_repo=analysis_repo,
        queue_repo=queue_repo,
        judge_client=_FakeJudgeClient(judge_json),
        eval_config=eval_config,
    )

    assert len(analysis_repo.inserts) == 1
    assert routing_repo.calls[0]["judge_result"].is_assignable_task is True
    assert queue_repo.pending[0][1] == ROUTE_CONVERSATION_ANALYSIS


def test_process_queue_row_skips_analysis_when_not_assignable():
    session_id = uuid4()
    user_message_id = uuid4()
    assistant_message_id = uuid4()
    queue_row = _queue_row(
        session_id=session_id,
        user_message_id=user_message_id,
        assistant_message_id=assistant_message_id,
        capture_proposed_task=False,
    )
    messages = [
        ChatMessageRow(user_message_id, session_id, "user", "Hi", datetime.now(timezone.utc)),
        ChatMessageRow(
            assistant_message_id, session_id, "assistant", "Hello", datetime.now(timezone.utc)
        ),
    ]
    judge_json = (
        '{"is_assignable_task": false, "confidence": 0.1, "sentiment_polarity": "positive", '
        '"themes": [], "rationale": "Greeting.", "suggested_title": null}'
    )
    routing_repo = _FakeRoutingRepo()
    analysis_repo = _FakeAnalysisRepo()
    queue_repo = _FakeQueueRepo()
    eval_config = type("Eval", (), {"judge_enabled": True})()

    process_queue_row(
        queue_row=queue_row,
        message_repo=_FakeMessageRepo(messages),
        routing_repo=routing_repo,
        analysis_repo=analysis_repo,
        queue_repo=queue_repo,
        judge_client=_FakeJudgeClient(judge_json),
        eval_config=eval_config,
    )

    assert analysis_repo.inserts == []
    assert queue_repo.pending[0][1] == ROUTE_MESSAGES_ONLY


def test_run_once_dry_run(monkeypatch):
    claimed = [_queue_row()]
    monkeypatch.setattr(
        judge_worker,
        "TurnEvalQueueRepository",
        lambda: type("Q", (), {"claim_pending_judge": lambda self, limit=1: claimed})(),
    )
    monkeypatch.setenv("LLM_SERVING_ENDPOINT_NAME", "test-endpoint")
    monkeypatch.setenv("JUDGE_ENABLED", "1")

    count = judge_worker.run_once(limit=1, dry_run=True)
    assert count == 1
