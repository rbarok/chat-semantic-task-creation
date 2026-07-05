"""Turn eval queue repository tests."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from repositories.turn_eval_queue import TurnEvalQueueRepository


class _RecordingConnection:
    def __init__(self, rows: list[dict] | dict) -> None:
        self._rows = rows if isinstance(rows, list) else [rows]
        self._call = 0
        self.last_sql: str | None = None
        self.last_params: tuple | None = None
        self.committed = False
        self.closed = False

    def execute(self, sql: str, params: tuple):
        self.last_sql = sql
        self.last_params = params

        class _Result:
            def __init__(self, connection: _RecordingConnection) -> None:
                self._connection = connection

            def fetchone(self):
                if self._connection._rows:
                    return self._connection._rows[0]
                return None

            def fetchall(self):
                return self._connection._rows

        return _Result(self)

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


def _queue_row(**overrides) -> dict:
    now = datetime.now(timezone.utc)
    base = {
        "id": uuid4(),
        "session_id": uuid4(),
        "user_message_id": uuid4(),
        "assistant_message_id": uuid4(),
        "turn_index": 0,
        "status": "pending_judge",
        "capture_proposed_task": False,
        "capture_task_title": None,
        "capture_task_description": None,
        "capture_endpoint": "capture-endpoint",
        "capture_latency_ms": 120.5,
        "capture_prompt_tokens": 10,
        "capture_completion_tokens": 20,
        "judge_routing": None,
        "mlflow_run_id": None,
        "retry_count": 0,
        "error_message": None,
        "judge_completed_at": None,
        "mlflow_completed_at": None,
        "created_at": now,
        "updated_at": now,
    }
    base.update(overrides)
    return base


def test_enqueue_turn_uses_parameterized_sql():
    row = _queue_row()
    conn = _RecordingConnection(row)
    repo = TurnEvalQueueRepository(connection_factory=lambda: conn)

    result = repo.enqueue_turn(
        session_id=row["session_id"],
        user_message_id=row["user_message_id"],
        assistant_message_id=row["assistant_message_id"],
        turn_index=0,
        capture_proposed_task=True,
        capture_task_title="Follow up",
    )

    assert result.status == "pending_judge"
    assert conn.committed is True
    assert conn.last_sql is not None
    assert "INSERT INTO app.turn_eval_queue" in conn.last_sql
    assert "pending_judge" in conn.last_sql
    assert "app.tasks" not in conn.last_sql.lower()


def test_claim_pending_judge_uses_skip_locked():
    row = _queue_row(status="processing_judge")
    conn = _RecordingConnection([row])
    repo = TurnEvalQueueRepository(connection_factory=lambda: conn)

    claimed = repo.claim_pending_judge(limit=1)

    assert len(claimed) == 1
    assert "FOR UPDATE SKIP LOCKED" in (conn.last_sql or "")


def test_mark_pending_mlflow_sets_judge_routing():
    queue_id = uuid4()
    conn = _RecordingConnection({})
    repo = TurnEvalQueueRepository(connection_factory=lambda: conn)

    repo.mark_pending_mlflow(queue_id=queue_id, judge_routing="route_conversation_analysis")

    assert conn.committed is True
    assert "pending_mlflow" in (conn.last_sql or "")
    assert conn.last_params == ("route_conversation_analysis", queue_id)
