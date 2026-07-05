"""Dry-run tests for turn_routing UC sync (Phase 4 — T67)."""

from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "sync_turn_routing_to_uc.py"
_spec = importlib.util.spec_from_file_location("sync_turn_routing_to_uc", _SCRIPT)
assert _spec and _spec.loader
sync_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sync_mod)


def test_build_merge_sql_metadata_only():
    row = {
        "routing_id": "r1",
        "session_id": "s1",
        "turn_index": 0,
        "judge_sentiment": "positive",
        "judge_assignable": True,
        "capture_proposed_task": True,
        "authoritative_decision": "pending",
        "user_action": None,
        "user_overrides_judge": None,
        "has_confirmed_task": False,
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "updated_at": datetime(2026, 1, 2, tzinfo=timezone.utc),
    }
    sql = sync_mod.build_merge_sql(
        catalog="dev_llm_chat",
        row=row,
        synced_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
    )
    assert "turn_routing_summary" in sql
    assert "assignment_source" in sql
    assert "awaiting_user" in sql
    assert "user_content" not in sql
    assert "assistant_content" not in sql
