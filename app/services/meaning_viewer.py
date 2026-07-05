"""L2 gate — block automation from mistaking temperature for permission to act."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Literal

logger = logging.getLogger(__name__)

AutonomyAction = Literal[
    "integrator",
    "judge",
    "mlflow",
    "insert_tasks",
    "chat_send",
]

ViewerOutcome = Literal["allow", "block", "escalate_human"]


@dataclass(frozen=True)
class MeaningViewerDecision:
    outcome: ViewerOutcome
    reason: str


_BLOCKED_ACTIONS = frozenset({"insert_tasks", "chat_send"})
_ALLOWED_ACTIONS = frozenset({"integrator", "judge", "mlflow"})


def evaluate_autonomous_action(action: AutonomyAction) -> MeaningViewerDecision:
    if action in _BLOCKED_ACTIONS:
        return MeaningViewerDecision(
            outcome="block",
            reason="human confirmation required before task persist or outbound chat",
        )
    if action in _ALLOWED_ACTIONS:
        return MeaningViewerDecision(outcome="allow", reason="tier-1 eval or pulse write permitted")
    return MeaningViewerDecision(outcome="block", reason="unknown autonomous action")


def assert_automation_allowed(action: AutonomyAction) -> None:
    decision = evaluate_autonomous_action(action)
    if decision.outcome == "block":
        logger.info("meaning viewer blocked action=%s", action)
        raise PermissionError(decision.reason)


def should_escalate_human(*, tension_index: float, queue_pressure: float) -> bool:
    return tension_index >= 0.55 and queue_pressure >= 0.5
