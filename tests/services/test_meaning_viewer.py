"""Meaning viewer L2 gate tests."""

from __future__ import annotations

import pytest

from services.meaning_viewer import assert_automation_allowed, evaluate_autonomous_action


def test_integrator_allowed():
    decision = evaluate_autonomous_action("integrator")
    assert decision.outcome == "allow"


def test_insert_tasks_blocked():
    decision = evaluate_autonomous_action("insert_tasks")
    assert decision.outcome == "block"
    with pytest.raises(PermissionError):
        assert_automation_allowed("insert_tasks")


def test_chat_send_blocked():
    with pytest.raises(PermissionError):
        assert_automation_allowed("chat_send")
