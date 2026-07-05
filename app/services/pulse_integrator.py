"""Integrate bucket metrics into regulated temperature scalars."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from services.pulse_metrics import (
    ANALYZER_VERSION,
    RawBucketMetrics,
    bucket_minutes,
    collect_bucket_metrics,
    min_turns_per_bucket,
)
from repositories.lakebase_connect import default_connection_factory

_RISK_THEME_KEYWORDS = frozenset(
    {"risk", "blocker", "urgent", "escalation", "deadline", "security", "access", "failure"}
)


def _clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, value))


def _ema(previous: float | None, current: float, alpha: float = 0.35) -> float:
    if previous is None:
        return current
    return alpha * current + (1.0 - alpha) * previous


@dataclass(frozen=True)
class BucketScalars:
    velocity_index: float
    tension_index: float
    frustration: float
    fear: float
    confidence: float
    queue_pressure: float
    temperature: float
    decision_latency: float | None
    override_rate: float | None
    mood_decision_gap: float
    message_count: int
    turn_count: int


def _raw_scalars(metrics: RawBucketMetrics) -> BucketScalars:
    velocity = _clamp(metrics.msgs_per_minute / 8.0)
    if metrics.burst_max_per_minute >= 5:
        velocity = _clamp(velocity + 0.15)

    judged = max(metrics.judge_turn_count, 1)
    neg_rate = metrics.negative_sentiment_count / judged
    change_rate = metrics.sentiment_changes / judged
    disagree_rate = metrics.disagreement_count / judged
    tension = _clamp(0.45 * neg_rate + 0.35 * change_rate + 0.20 * disagree_rate)

    frustration = _clamp(0.6 * neg_rate + 0.4 * (1.0 - (metrics.avg_judge_confidence or 0.5)))

    risk_hits = sum(1 for tag in metrics.theme_tags if any(k in tag.lower() for k in _RISK_THEME_KEYWORDS))
    fear_base = min(risk_hits / 5.0, 1.0)
    fear = _clamp(0.5 * fear_base + 0.5 * (1.0 - (metrics.avg_judge_confidence or 0.5)))

    pos_rate = metrics.positive_sentiment_count / judged
    confidence = _clamp(0.5 * (metrics.avg_judge_confidence or 0.5) + 0.5 * pos_rate)

    queue_total = metrics.queue_pending_judge + metrics.queue_pending_mlflow + metrics.proposals_pending
    queue_pressure = _clamp(queue_total / 10.0)

    temperature = _clamp(
        0.25 * velocity + 0.30 * tension + 0.20 * frustration + 0.25 * queue_pressure
    )

    override_rate = (
        metrics.override_count / metrics.judge_turn_count if metrics.judge_turn_count > 0 else None
    )

    mood_decision_gap = 0.0
    if tension >= 0.5 and metrics.user_actions_count == 0 and metrics.turn_count >= min_turns_per_bucket():
        mood_decision_gap = _clamp(tension - 0.3)

    return BucketScalars(
        velocity_index=round(velocity, 4),
        tension_index=round(tension, 4),
        frustration=round(frustration, 4),
        fear=round(fear, 4),
        confidence=round(confidence, 4),
        queue_pressure=round(queue_pressure, 4),
        temperature=round(temperature, 4),
        decision_latency=metrics.avg_decision_latency_seconds,
        override_rate=round(override_rate, 4) if override_rate is not None else None,
        mood_decision_gap=round(mood_decision_gap, 4),
        message_count=metrics.message_count,
        turn_count=metrics.turn_count,
    )


def regulate_scalars(
    raw: BucketScalars,
    previous: BucketScalars | None,
    *,
    min_turns: int | None = None,
) -> BucketScalars | None:
    threshold = min_turns if min_turns is not None else min_turns_per_bucket()
    # One user+assistant exchange is enough while judge/routing catches up.
    has_enough = raw.turn_count >= threshold or raw.message_count >= 2
    if not has_enough:
        return None

    if previous is None:
        return raw

    return BucketScalars(
        velocity_index=round(_ema(previous.velocity_index, raw.velocity_index), 4),
        tension_index=round(_ema(previous.tension_index, raw.tension_index), 4),
        frustration=round(_ema(previous.frustration, raw.frustration), 4),
        fear=round(_ema(previous.fear, raw.fear), 4),
        confidence=round(_ema(previous.confidence, raw.confidence), 4),
        queue_pressure=round(_ema(previous.queue_pressure, raw.queue_pressure), 4),
        temperature=round(_ema(previous.temperature, raw.temperature), 4),
        decision_latency=raw.decision_latency,
        override_rate=raw.override_rate,
        mood_decision_gap=raw.mood_decision_gap,
        message_count=raw.message_count,
        turn_count=raw.turn_count,
    )


def integrate_bucket(
    session_id: UUID,
    bucket_start: datetime,
    bucket_end: datetime,
    previous: BucketScalars | None,
) -> tuple[BucketScalars | None, RawBucketMetrics]:
    metrics = collect_bucket_metrics(session_id, bucket_start, bucket_end)
    raw = _raw_scalars(metrics)
    regulated = regulate_scalars(raw, previous)
    return regulated, metrics


def default_bucket_window(*, end: datetime | None = None) -> tuple[datetime, datetime]:
    end_at = end or datetime.now(timezone.utc)
    if end_at.tzinfo is None:
        end_at = end_at.replace(tzinfo=timezone.utc)
    minutes = bucket_minutes()
    start = end_at - timedelta(minutes=minutes)
    return start, end_at


def session_activity_bucket_window(session_id: UUID) -> tuple[datetime, datetime] | None:
    """Align bucket to last session message activity — not wall-clock now."""
    with default_connection_factory()() as conn:
        row = conn.execute(
            """
            SELECT MIN(created_at) AS first_at, MAX(created_at) AS last_at
            FROM app.messages
            WHERE session_id = %s
            """,
            (session_id,),
        ).fetchone()
    if not row or row["last_at"] is None:
        return None

    end_at = row["last_at"]
    first_at = row["first_at"]
    if end_at.tzinfo is None:
        end_at = end_at.replace(tzinfo=timezone.utc)
    if first_at and first_at.tzinfo is None:
        first_at = first_at.replace(tzinfo=timezone.utc)

    minutes = bucket_minutes()
    start = end_at - timedelta(minutes=minutes)
    if first_at and start < first_at:
        start = first_at
    return start, end_at


def analyzer_version() -> str:
    return os.environ.get("PULSE_ANALYZER_VERSION", ANALYZER_VERSION)
