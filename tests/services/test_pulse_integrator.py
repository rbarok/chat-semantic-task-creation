"""Pulse integrator unit tests."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from services.pulse_integrator import (
    BucketScalars,
    regulate_scalars,
    session_activity_bucket_window,
)
from services.pulse_metrics import RawBucketMetrics


def _raw_metrics(**overrides) -> RawBucketMetrics:
    base = dict(
        message_count=10,
        user_message_count=5,
        turn_count=5,
        msgs_per_minute=4.0,
        burst_max_per_minute=3.0,
        negative_sentiment_count=2,
        neutral_sentiment_count=2,
        positive_sentiment_count=1,
        sentiment_changes=2,
        disagreement_count=1,
        override_count=0,
        judge_turn_count=5,
        avg_judge_confidence=0.6,
        queue_pending_judge=1,
        queue_pending_mlflow=0,
        proposals_pending=1,
        tasks_confirmed=0,
        user_actions_count=1,
        avg_decision_latency_seconds=120.0,
        eval_events_count=1,
        theme_tags=["deploy"],
    )
    base.update(overrides)
    return RawBucketMetrics(**base)


def test_regulate_scalars_allows_one_exchange():
    raw = BucketScalars(
        velocity_index=0.2,
        tension_index=0.2,
        frustration=0.2,
        fear=0.1,
        confidence=0.6,
        queue_pressure=0.1,
        temperature=0.2,
        decision_latency=None,
        override_rate=None,
        mood_decision_gap=0.0,
        message_count=2,
        turn_count=0,
    )
    assert regulate_scalars(raw, None, min_turns=3) is not None


def test_regulate_scalars_rejects_insufficient_evidence():
    raw = BucketScalars(
        velocity_index=0.5,
        tension_index=0.4,
        frustration=0.3,
        fear=0.2,
        confidence=0.6,
        queue_pressure=0.1,
        temperature=0.4,
        decision_latency=None,
        override_rate=None,
        mood_decision_gap=0.0,
        message_count=1,
        turn_count=1,
    )
    assert regulate_scalars(raw, None, min_turns=3) is None


def test_regulate_scalars_smooths_spike():
    previous = BucketScalars(
        velocity_index=0.2,
        tension_index=0.2,
        frustration=0.2,
        fear=0.2,
        confidence=0.7,
        queue_pressure=0.1,
        temperature=0.25,
        decision_latency=100.0,
        override_rate=0.0,
        mood_decision_gap=0.0,
        message_count=8,
        turn_count=4,
    )
    spike = BucketScalars(
        velocity_index=0.95,
        tension_index=0.9,
        frustration=0.85,
        fear=0.8,
        confidence=0.3,
        queue_pressure=0.8,
        temperature=0.9,
        decision_latency=50.0,
        override_rate=0.5,
        mood_decision_gap=0.4,
        message_count=12,
        turn_count=6,
    )
    smoothed = regulate_scalars(spike, previous, min_turns=3)
    assert smoothed is not None
    assert smoothed.velocity_index < spike.velocity_index
    assert smoothed.tension_index < spike.tension_index


def test_raw_scalars_from_metrics_via_integrator():
    from services.pulse_integrator import _raw_scalars

    scalars = _raw_scalars(_raw_metrics())
    assert 0 <= scalars.temperature <= 1
    assert scalars.turn_count == 5


class FakeConn:
    def __init__(self, row):
        self._row = row

    def execute(self, sql, params=()):
        return self

    def fetchone(self):
        return self._row

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeFactory:
    def __init__(self, row):
        self._row = row

    def __call__(self):
        return FakeConn(self._row)


def test_session_activity_bucket_uses_last_message_time(monkeypatch):
    sid = UUID("550e8400-e29b-41d4-a716-446655440000")
    last = datetime(2026, 6, 1, 12, 10, tzinfo=timezone.utc)
    first = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(
        "services.pulse_integrator.default_connection_factory",
        lambda: FakeFactory({"first_at": first, "last_at": last}),
    )
    start, end = session_activity_bucket_window(sid)
    assert end == last
    assert start >= first
