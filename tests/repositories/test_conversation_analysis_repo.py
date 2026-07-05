"""Conversation analysis repository and persist policy tests."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest

from llm.judge_parser import JudgeResult
from llm.persist_policy import should_persist_analysis
from repositories.conversation_analysis import ConversationAnalysisRepository


def _judge(*, assignable: bool) -> JudgeResult:
    return JudgeResult(
        is_assignable_task=assignable,
        confidence=0.9 if assignable else 0.1,
        sentiment_polarity="neutral",
        themes=["follow-up"] if assignable else [],
        rationale="Test rationale.",
        suggested_title="Follow up" if assignable else None,
    )


def test_should_persist_analysis_when_assignable():
    assert should_persist_analysis(_judge(assignable=True)) is True


def test_should_persist_analysis_when_not_assignable():
    assert should_persist_analysis(_judge(assignable=False)) is False


class _RecordingConnection:
    def __init__(self, row: dict) -> None:
        self.row = row
        self.last_sql: str | None = None
        self.last_params: tuple | None = None
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def execute(self, sql: str, params: tuple):
        self.last_sql = sql
        self.last_params = params

        class _Result:
            def __init__(self, connection: _RecordingConnection) -> None:
                self._connection = connection

            def fetchone(self):
                return self._connection.row

        return _Result(self)

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True

    def close(self) -> None:
        self.closed = True


def test_insert_flagged_turn_uses_parameterized_sql():
    session_id = uuid4()
    user_msg_id = uuid4()
    assistant_msg_id = uuid4()
    analysis_id = uuid4()
    now = datetime.now(timezone.utc)

    conn = _RecordingConnection(
        {
            "id": analysis_id,
            "session_id": session_id,
            "user_message_id": user_msg_id,
            "assistant_message_id": assistant_msg_id,
            "user_content": "Remind me",
            "assistant_content": "Sure",
            "is_assignable_task": True,
            "confidence": 0.9,
            "sentiment_polarity": "neutral",
            "themes": ["follow-up"],
            "rationale": "Actionable.",
            "suggested_title": "Follow up",
            "mlflow_run_id": "run-abc",
            "created_at": now,
        }
    )
    repo = ConversationAnalysisRepository(connection_factory=lambda: conn)

    row = repo.insert_flagged_turn(
        session_id=session_id,
        user_message_id=user_msg_id,
        assistant_message_id=assistant_msg_id,
        user_content="Remind me",
        assistant_content="Sure",
        judge_result=_judge(assignable=True),
        mlflow_run_id="run-abc",
    )

    assert row.id == analysis_id
    assert conn.committed is True
    assert conn.last_sql is not None
    assert "INSERT INTO app.conversation_analysis" in conn.last_sql
    assert "%s" in conn.last_sql
    assert "app.tasks" not in conn.last_sql.lower()
    assert conn.last_params[0] == session_id
    assert conn.last_params[3] == "Remind me"
    assert conn.last_params[4] == "Sure"
    assert conn.last_params[5] is True


def test_insert_flagged_turn_rejects_non_assignable():
    repo = ConversationAnalysisRepository(connection_factory=lambda: _RecordingConnection({}))

    with pytest.raises(ValueError, match="not assignable"):
        repo.insert_flagged_turn(
            session_id=uuid4(),
            user_message_id=uuid4(),
            assistant_message_id=uuid4(),
            user_content="hello",
            assistant_content="hi",
            judge_result=_judge(assignable=False),
        )
