"""Pulse runner LLM enrich wiring tests."""

from __future__ import annotations

from datetime import datetime, timezone

from services.pulse_integrator import BucketScalars
from services.pulse_metrics import RawBucketMetrics
from services.pulse_runner import _maybe_enrich_events


def _scalars() -> BucketScalars:
    return BucketScalars(
        velocity_index=0.3,
        tension_index=0.5,
        frustration=0.4,
        fear=0.2,
        confidence=0.6,
        queue_pressure=0.1,
        temperature=0.45,
        decision_latency=None,
        override_rate=None,
        mood_decision_gap=0.0,
        message_count=6,
        turn_count=3,
    )


def _metrics() -> RawBucketMetrics:
    return RawBucketMetrics(
        message_count=6,
        user_message_count=3,
        turn_count=3,
        msgs_per_minute=2.0,
        burst_max_per_minute=3.0,
        negative_sentiment_count=1,
        neutral_sentiment_count=1,
        positive_sentiment_count=1,
        sentiment_changes=1,
        disagreement_count=0,
        override_count=0,
        judge_turn_count=3,
        avg_judge_confidence=0.7,
        queue_pending_judge=0,
        queue_pending_mlflow=0,
        proposals_pending=0,
        tasks_confirmed=0,
        user_actions_count=0,
        avg_decision_latency_seconds=None,
        eval_events_count=0,
        theme_tags=["deploy"],
    )


def test_maybe_enrich_skipped_when_disabled(monkeypatch):
    monkeypatch.setenv("PULSE_LLM_ENRICH_ENABLED", "0")
    bucket_start = datetime.now(timezone.utc)
    result = _maybe_enrich_events(
        [],
        scalars=_scalars(),
        previous=None,
        metrics=_metrics(),
        bucket_start=bucket_start,
    )
    assert result == []


def test_maybe_enrich_prepends_bucket_narrative(monkeypatch):
    monkeypatch.setenv("PULSE_LLM_ENRICH_ENABLED", "1")
    monkeypatch.setattr(
        "llm.pulse_enrich.enrich_bucket_summary",
        lambda *args, **kwargs: "Team tension eased while confidence held steady.",
    )
    bucket_start = datetime.now(timezone.utc)
    result = _maybe_enrich_events(
        [],
        scalars=_scalars(),
        previous=None,
        metrics=_metrics(),
        bucket_start=bucket_start,
    )
    assert len(result) == 1
    assert result[0].event_type == "bucket_narrative"
    assert "tension eased" in result[0].summary
