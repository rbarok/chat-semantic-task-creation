"""Single source of truth for Temperature / sentiment dimension metadata."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

DimensionStatus = Literal["live", "planned"]
ValueFormat = Literal["percent", "seconds"]


@dataclass(frozen=True)
class PulseDimension:
    key: str
    label: str
    category: str
    description: str
    leadership_use: str
    format: ValueFormat = "percent"
    status: DimensionStatus = "live"
    source_fields: tuple[str, ...] = ()


PULSE_CATEGORIES: dict[str, str] = {
    "composite": "Overall",
    "pace": "Pace & debate",
    "semantics": "Semantic climate",
    "mood": "Mood & risk",
    "operations": "Operations pressure",
    "human_alignment": "Human alignment",
}

# Live bucket scalars — aligned with phase5 four pressure dimensions + composite.
GAUGE_DIMENSIONS: tuple[PulseDimension, ...] = (
    PulseDimension(
        key="temperature",
        label="Temperature",
        category="composite",
        description="Weighted blend of pace, tension, mood, and queue pressure.",
        leadership_use="How hot the conversation arc feels right now.",
    ),
    PulseDimension(
        key="velocity_index",
        label="Debate heat",
        category="pace",
        description="Message velocity and burstiness in the bucket.",
        leadership_use="Is the room accelerating faster than decisions can follow?",
        source_fields=("app.messages",),
    ),
    PulseDimension(
        key="tension_index",
        label="Semantic tension",
        category="semantics",
        description="Negative sentiment density, polarity shifts, and capture/judge disagreement.",
        leadership_use="Where language signals friction or unresolved disagreement.",
        source_fields=("app.turn_routing", "app.conversation_analysis"),
    ),
    PulseDimension(
        key="frustration",
        label="Frustration",
        category="mood",
        description="Sustained negative judge sentiment with low confidence.",
        leadership_use="Early signal that people may feel blocked or unheard.",
        source_fields=("app.turn_routing", "app.conversation_analysis"),
    ),
    PulseDimension(
        key="fear",
        label="Risk vigilance",
        category="mood",
        description="Risk, access, and escalation themes combined with low judge confidence.",
        leadership_use="Whether the room is scanning for threats, blockers, or deadlines.",
        source_fields=("app.turn_routing", "app.conversation_analysis"),
    ),
    PulseDimension(
        key="confidence",
        label="Confidence",
        category="mood",
        description="Positive sentiment blended with judge confidence.",
        leadership_use="Whether the team feels steady enough to decide.",
        source_fields=("app.turn_routing", "app.conversation_analysis"),
    ),
    PulseDimension(
        key="queue_pressure",
        label="Queue pressure",
        category="operations",
        description="Pending judge, MLflow, and proposal backlog in the bucket.",
        leadership_use="Pipeline stress that can push rushed human decisions.",
        source_fields=("app.turn_eval_queue", "app.task_proposals"),
    ),
)

EFFICIENCY_DIMENSIONS: tuple[PulseDimension, ...] = (
    PulseDimension(
        key="decision_latency",
        label="Decision latency",
        category="human_alignment",
        description="Seconds from proposal or flag to human action.",
        leadership_use="Fast decisions under low tension vs rushed under heat.",
        format="seconds",
        source_fields=("app.turn_routing", "app.turn_eval_events"),
    ),
    PulseDimension(
        key="override_rate",
        label="Override rate",
        category="human_alignment",
        description="Share of judged turns where leadership overrides the machine read.",
        leadership_use="How often human touch corrects automated sentiment.",
        source_fields=("app.turn_routing",),
    ),
    PulseDimension(
        key="mood_decision_gap",
        label="Mood–decision gap",
        category="human_alignment",
        description="Elevated tension without a corresponding Review action in the bucket.",
        leadership_use="The room changed; leadership may not have looked yet.",
        source_fields=("app.turn_routing", "app.turn_eval_events"),
    ),
    PulseDimension(
        key="dismiss_under_tension",
        label="Dismiss under tension",
        category="human_alignment",
        description="Dismissals when semantic tension is elevated.",
        leadership_use="Possible avoidance vs healthy triage — planned for a future bucket.",
        status="planned",
        source_fields=("app.turn_routing", "app.turn_eval_events"),
    ),
    PulseDimension(
        key="confirm_under_pressure",
        label="Confirm under pressure",
        category="human_alignment",
        description="Task confirms when queue pressure is high.",
        leadership_use="Risk of throughput over care — planned for a future bucket.",
        status="planned",
        source_fields=("app.task_proposals", "app.tasks"),
    ),
)

CHART_DIMENSION_KEYS: tuple[str, ...] = ("temperature", "tension_index", "velocity_index", "queue_pressure")


def dimension_catalog() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in (*GAUGE_DIMENSIONS, *EFFICIENCY_DIMENSIONS):
        rows.append(
            {
                "key": item.key,
                "label": item.label,
                "category": item.category,
                "category_label": PULSE_CATEGORIES[item.category],
                "description": item.description,
                "leadership_use": item.leadership_use,
                "format": item.format,
                "status": item.status,
                "source_fields": list(item.source_fields),
            }
        )
    return rows


def scalar_value(point: dict[str, Any], key: str) -> float | None:
    value = point.get(key)
    if value is None:
        return None
    return float(value)


def efficiency_value(efficiency: dict[str, Any], key: str) -> float | None:
    value = efficiency.get(key)
    if value is None:
        return None
    return float(value)


def company_posture(
    *,
    temperature: float | None,
    tension: float | None,
    frustration: float | None,
    confidence: float | None,
) -> str:
    """Generic leadership posture label — no PII."""
    if temperature is None and tension is None:
        return "gathering"
    temp = temperature or 0.0
    tens = tension or 0.0
    frust = frustration or 0.0
    conf = confidence or 0.0
    if temp >= 0.65 or tens >= 0.65 or frust >= 0.6:
        return "strained"
    if conf >= 0.6 and temp < 0.45 and tens < 0.4:
        return "steady"
    if tens >= 0.45 or frust >= 0.45:
        return "elevated"
    return "mixed"
