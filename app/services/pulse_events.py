"""Change-point detection, semantic currents, and care-oriented suggestions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from services.pulse_integrator import BucketScalars
from services.pulse_metrics import RawBucketMetrics

EventType = Literal[
    "mood_shift",
    "tension_spike",
    "velocity_spike",
    "queue_surge",
    "current_emerged",
    "support_suggested",
    "task_suggestion",
    "decision_misalignment",
    "bucket_narrative",
]

SuggestionKind = Literal["slow_down", "check_in", "review_queue", "consider_task"]

_SPIKE_DELTA = 0.15


@dataclass(frozen=True)
class PulseEventDraft:
    event_type: EventType
    summary: str
    dimension: str | None
    delta: float | None
    suggestion_kind: SuggestionKind | None
    bucket_start: datetime | None


def detect_events(
    current: BucketScalars,
    previous: BucketScalars | None,
    metrics: RawBucketMetrics,
    *,
    bucket_start: datetime,
) -> list[PulseEventDraft]:
    events: list[PulseEventDraft] = []

    if previous is not None:
        tension_delta = current.tension_index - previous.tension_index
        if tension_delta >= _SPIKE_DELTA:
            events.append(
                PulseEventDraft(
                    event_type="tension_spike",
                    summary="Semantic tension rose across recent turns — consider pausing new task approvals.",
                    dimension="tension_index",
                    delta=round(tension_delta, 4),
                    suggestion_kind="slow_down",
                    bucket_start=bucket_start,
                )
            )
        elif abs(current.frustration - previous.frustration) >= _SPIKE_DELTA:
            events.append(
                PulseEventDraft(
                    event_type="mood_shift",
                    summary="Mood shifted in this session window — review recent turns before deciding.",
                    dimension="frustration",
                    delta=round(current.frustration - previous.frustration, 4),
                    suggestion_kind="check_in",
                    bucket_start=bucket_start,
                )
            )

        velocity_delta = current.velocity_index - previous.velocity_index
        if velocity_delta >= _SPIKE_DELTA and current.queue_pressure < 0.4:
            events.append(
                PulseEventDraft(
                    event_type="velocity_spike",
                    summary="Message rate spiked — debate intensity high; queue unchanged.",
                    dimension="velocity_index",
                    delta=round(velocity_delta, 4),
                    suggestion_kind="check_in",
                    bucket_start=bucket_start,
                )
            )

        queue_delta = current.queue_pressure - previous.queue_pressure
        if queue_delta >= _SPIKE_DELTA:
            events.append(
                PulseEventDraft(
                    event_type="queue_surge",
                    summary="Pending eval or proposal backlog increased — pipeline pressure, not necessarily mood.",
                    dimension="queue_pressure",
                    delta=round(queue_delta, 4),
                    suggestion_kind="review_queue",
                    bucket_start=bucket_start,
                )
            )

    if current.mood_decision_gap >= 0.3:
        events.append(
            PulseEventDraft(
                event_type="decision_misalignment",
                summary="Room tension rose without corresponding human decisions in this window.",
                dimension="mood_decision_gap",
                delta=current.mood_decision_gap,
                suggestion_kind="slow_down",
                bucket_start=bucket_start,
            )
        )

    if current.tension_index >= 0.55 and current.queue_pressure >= 0.5:
        events.append(
            PulseEventDraft(
                event_type="support_suggested",
                summary="High tension with backlog — leadership check-in may help before more task approvals.",
                dimension="temperature",
                delta=current.temperature,
                suggestion_kind="check_in",
                bucket_start=bucket_start,
            )
        )

    if metrics.theme_tags and current.tension_index >= 0.45:
        top = metrics.theme_tags[0]
        events.append(
            PulseEventDraft(
                event_type="task_suggestion",
                summary=(
                    f"Theme “{top[:40]}” active — if you create work, prefer clarifying ownership "
                    "over adding parallel tasks."
                ),
                dimension="tension_index",
                delta=current.tension_index,
                suggestion_kind="consider_task",
                bucket_start=bucket_start,
            )
        )

    return events


def append_bucket_narrative_event(
    events: list[PulseEventDraft],
    narrative: str,
    scalars: BucketScalars,
    *,
    bucket_start: datetime,
) -> list[PulseEventDraft]:
    """Prepend LLM bucket narrative — metadata-only summary for leadership timeline."""
    cleaned = narrative.strip()
    if not cleaned:
        return events
    draft = PulseEventDraft(
        event_type="bucket_narrative",
        summary=cleaned[:500],
        dimension="temperature",
        delta=scalars.temperature,
        suggestion_kind=None,
        bucket_start=bucket_start,
    )
    return [draft, *events]


def cluster_currents(
    session_id: UUID,
    theme_tags: list[str],
    *,
    now: datetime,
) -> list[tuple[str, str, list[str]]]:
    """Return (title, summary, tags) tuples for semantic currents."""
    if not theme_tags:
        return []
    seen: set[str] = set()
    currents: list[tuple[str, str, list[str]]] = []
    for tag in theme_tags:
        key = tag.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        title = tag.strip()[:80]
        summary = f"Recurring theme in session discussion — {title}."
        currents.append((title, summary, [title]))
    return currents[:5]
