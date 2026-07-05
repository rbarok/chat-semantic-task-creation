"""Dataclasses and row mappers for pulse temperature tables."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class SessionPulseSummary:
    session_id: UUID
    title: str | None
    updated_at: datetime
    latest_temperature: float | None
    latest_tension: float | None


@dataclass(frozen=True)
class TimeseriesRow:
    bucket_start: datetime
    bucket_end: datetime
    velocity_index: float | None
    tension_index: float | None
    frustration: float | None
    fear: float | None
    confidence: float | None
    queue_pressure: float | None
    temperature: float | None
    decision_latency: float | None
    override_rate: float | None
    mood_decision_gap: float | None
    message_count: int
    turn_count: int


@dataclass(frozen=True)
class PulseEventRow:
    event_at: datetime
    event_type: str
    summary: str
    dimension: str | None
    delta: float | None
    suggestion_kind: str | None


@dataclass(frozen=True)
class SemanticCurrentRow:
    title: str
    summary: str | None
    concept_tags: list[str]
    status: str
    turn_count: int
    linked_task_count: int
    last_seen_at: datetime


@dataclass(frozen=True)
class CompanySentimentSummary:
    session_count: int
    updated_at: datetime | None
    temperature: float | None
    tension_index: float | None
    frustration: float | None
    fear: float | None
    confidence: float | None
    queue_pressure: float | None
    velocity_index: float | None
    active_theme_count: int


def parse_concept_tags(raw: object) -> list[str]:
    if isinstance(raw, list):
        return [str(tag) for tag in raw]
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(tag) for tag in parsed]
        except json.JSONDecodeError:
            return []
    return []


def row_to_timeseries(row: dict) -> TimeseriesRow:
    return TimeseriesRow(
        bucket_start=row["bucket_start"],
        bucket_end=row["bucket_end"],
        velocity_index=float(row["velocity_index"]) if row["velocity_index"] is not None else None,
        tension_index=float(row["tension_index"]) if row["tension_index"] is not None else None,
        frustration=float(row["frustration"]) if row["frustration"] is not None else None,
        fear=float(row["fear"]) if row["fear"] is not None else None,
        confidence=float(row["confidence"]) if row["confidence"] is not None else None,
        queue_pressure=float(row["queue_pressure"]) if row["queue_pressure"] is not None else None,
        temperature=float(row["temperature"]) if row["temperature"] is not None else None,
        decision_latency=float(row["decision_latency"]) if row["decision_latency"] is not None else None,
        override_rate=float(row["override_rate"]) if row["override_rate"] is not None else None,
        mood_decision_gap=float(row["mood_decision_gap"]) if row["mood_decision_gap"] is not None else None,
        message_count=int(row["message_count"]),
        turn_count=int(row["turn_count"]),
    )


# Backward-compatible aliases for tests and internal callers.
_parse_concept_tags = parse_concept_tags
_row_to_timeseries = row_to_timeseries
