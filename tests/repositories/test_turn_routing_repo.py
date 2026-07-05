"""Turn routing repository and user-precedence helper tests."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from llm.judge_parser import JudgeResult
from repositories.turn_routing import (
    TurnRoutingRepository,
    compute_capture_judge_agreement,
    compute_user_overrides_judge,
)


def _judge(*, assignable: bool) -> JudgeResult:
    return JudgeResult(
        is_assignable_task=assignable,
        confidence=0.9 if assignable else 0.1,
        sentiment_polarity="neutral",
        themes=["follow-up"] if assignable else [],
        rationale="Test rationale.",
        suggested_title="Follow up" if assignable else None,
    )


def test_compute_user_overrides_judge_when_user_accepts_but_judge_not_assignable():
    assert compute_user_overrides_judge(user_action="accepted", judge_assignable=False) is True


def test_compute_user_overrides_judge_when_user_rejects_but_judge_assignable():
    assert compute_user_overrides_judge(user_action="rejected", judge_assignable=True) is True


def test_compute_user_overrides_judge_when_user_agrees_with_judge():
    assert compute_user_overrides_judge(user_action="accepted", judge_assignable=True) is False
    assert compute_user_overrides_judge(user_action="rejected", judge_assignable=False) is False


def test_compute_capture_judge_agreement():
    assert compute_capture_judge_agreement(capture_proposed_task=True, judge_assignable=True) is True
    assert compute_capture_judge_agreement(capture_proposed_task=True, judge_assignable=False) is False


class _RecordingConnection:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows
        self._index = 0
        self.last_sql: str | None = None
        self.last_params: tuple | None = None
        self.committed = False

    def execute(self, sql: str, params: tuple = ()):
        self.last_sql = sql
        self.last_params = params

        class _Result:
            def __init__(self, connection: _RecordingConnection) -> None:
                self._connection = connection

            def fetchone(self):
                if self._connection._index < len(self._connection._rows):
                    row = self._connection._rows[self._connection._index]
                    self._connection._index += 1
                    return row
                return None

        return _Result(self)

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        pass

    def close(self) -> None:
        pass


def _routing_row(**overrides) -> dict:
    now = datetime.now(timezone.utc)
    base = {
        "id": uuid4(),
        "session_id": uuid4(),
        "user_message_id": uuid4(),
        "assistant_message_id": uuid4(),
        "turn_index": 0,
        "capture_proposed_task": True,
        "capture_task_title": "Follow up",
        "capture_task_description": None,
        "judge_assignable": False,
        "judge_confidence": 0.1,
        "judge_sentiment": "neutral",
        "judge_suggested_title": None,
        "judge_themes": [],
        "judge_rationale": "Not actionable.",
        "judge_endpoint": "judge-endpoint",
        "judge_latency_ms": 200.0,
        "capture_judge_agreement": False,
        "judge_routing": "route_messages_only",
        "user_action": None,
        "authoritative_decision": "pending",
        "user_overrides_judge": None,
        "analysis_id": None,
        "mlflow_run_id": None,
        "created_at": now,
        "updated_at": now,
    }
    base.update(overrides)
    return base


def test_patch_user_action_sets_authoritative_decision_user():
    session_id = uuid4()
    user_message_id = uuid4()
    existing = {"id": uuid4(), "judge_assignable": False}
    updated = _routing_row(
        session_id=session_id,
        user_message_id=user_message_id,
        user_action="accepted",
        authoritative_decision="user",
        user_overrides_judge=True,
    )
    conn = _RecordingConnection([existing, updated])
    repo = TurnRoutingRepository(connection_factory=lambda: conn)

    row = repo.patch_user_action(
        session_id=session_id,
        user_message_id=user_message_id,
        user_action="accepted",
    )

    assert row is not None
    assert row.authoritative_decision == "user"
    assert row.user_overrides_judge is True
    assert conn.committed is True
    assert "authoritative_decision = 'user'" in (conn.last_sql or "")


def test_upsert_from_judge_uses_parameterized_sql():
    row = _routing_row(judge_assignable=True, capture_judge_agreement=True)
    conn = _RecordingConnection([row])
    repo = TurnRoutingRepository(connection_factory=lambda: conn)

    result = repo.upsert_from_judge(
        session_id=row["session_id"],
        user_message_id=row["user_message_id"],
        assistant_message_id=row["assistant_message_id"],
        turn_index=0,
        capture_proposed_task=True,
        capture_task_title="Follow up",
        capture_task_description=None,
        judge_result=_judge(assignable=True),
        judge_routing="route_conversation_analysis",
    )

    assert result.judge_assignable is True
    assert conn.last_sql is not None
    assert "INSERT INTO app.turn_routing" in conn.last_sql
    assert "app.tasks" not in conn.last_sql.lower()
