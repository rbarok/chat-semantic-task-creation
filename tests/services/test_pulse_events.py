"""Pulse events detection tests."""

from __future__ import annotations

from datetime import datetime, timezone

from services.pulse_events import detect_events
from services.pulse_integrator import BucketScalars
from services.pulse_metrics import RawBucketMetrics


def _bucket(**kwargs) -> BucketScalars:
    base = dict(
        velocity_index=0.3,
        tension_index=0.3,
        frustration=0.3,
        fear=0.2,
        confidence=0.6,
        queue_pressure=0.2,
        temperature=0.35,
        decision_latency=90.0,
        override_rate=0.1,
        mood_decision_gap=0.0,
        message_count=8,
        turn_count=4,
    )
    base.update(kwargs)
    return BucketScalars(**base)


def _metrics(**kwargs) -> RawBucketMetrics:
    base = dict(
        message_count=8,
        user_message_count=4,
        turn_count=4,
        msgs_per_minute=3.0,
        burst_max_per_minute=2.0,
        negative_sentiment_count=1,
        neutral_sentiment_count=2,
        positive_sentiment_count=1,
        sentiment_changes=1,
        disagreement_count=0,
        override_count=0,
        judge_turn_count=4,
        avg_judge_confidence=0.7,
        queue_pending_judge=0,
        queue_pending_mlflow=0,
        proposals_pending=0,
        tasks_confirmed=0,
        user_actions_count=1,
        avg_decision_latency_seconds=60.0,
        eval_events_count=0,
        theme_tags=[],
    )
    base.update(kwargs)
    return RawBucketMetrics(**base)


def test_queue_surge_distinct_from_velocity_spike():
    previous = _bucket(queue_pressure=0.1, velocity_index=0.2)
    current = _bucket(queue_pressure=0.7, velocity_index=0.25)
    events = detect_events(
        current,
        previous,
        _metrics(queue_pending_judge=5, proposals_pending=3),
        bucket_start=datetime.now(timezone.utc),
    )
    types = {e.event_type for e in events}
    assert "queue_surge" in types
    assert "velocity_spike" not in types


def test_decision_misalignment_when_tension_without_actions():
    current = _bucket(tension_index=0.7, mood_decision_gap=0.45)
    events = detect_events(
        current,
        None,
        _metrics(user_actions_count=0, turn_count=5),
        bucket_start=datetime.now(timezone.utc),
    )
    assert any(e.event_type == "decision_misalignment" for e in events)
