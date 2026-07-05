"""Sync pulse to UC script tests."""

from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "sync_pulse_to_uc.py"
_spec = importlib.util.spec_from_file_location("sync_pulse_to_uc", _SCRIPT)
assert _spec and _spec.loader
sync_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sync_mod)


def test_build_merge_sql_uses_session_ref_not_uuid():
    row = {
        "session_id": UUID("550e8400-e29b-41d4-a716-446655440000"),
        "bucket_start": datetime(2026, 7, 2, 10, 0, tzinfo=timezone.utc),
        "bucket_end": datetime(2026, 7, 2, 10, 10, tzinfo=timezone.utc),
        "velocity_index": 0.4,
        "tension_index": 0.3,
        "frustration": 0.2,
        "fear": 0.1,
        "confidence": 0.7,
        "queue_pressure": 0.15,
        "temperature": 0.35,
        "decision_latency": 80.0,
        "override_rate": 0.05,
        "mood_decision_gap": 0.0,
        "message_count": 6,
        "turn_count": 4,
        "event_count": 1,
    }
    sql = sync_mod.build_merge_sql(
        catalog="dev_llm_chat",
        row=row,
        synced_at=datetime.now(timezone.utc),
    )
    assert "550e8400" not in sql
    assert "session_ref" in sql
    assert "pulse_temperature_summary" in sql
