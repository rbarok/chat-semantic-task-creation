"""Pulse enrich prompt tests."""

from __future__ import annotations

from services.pulse_integrator import BucketScalars
from services.pulse_metrics import RawBucketMetrics


def test_enrich_disabled_by_default(monkeypatch):
    monkeypatch.delenv("PULSE_LLM_ENRICH_ENABLED", raising=False)
    from llm.pulse_enrich import enrich_bucket_summary, pulse_llm_enrich_enabled

    assert pulse_llm_enrich_enabled() is False
    scalars = BucketScalars(
        velocity_index=0.3,
        tension_index=0.4,
        frustration=0.2,
        fear=0.1,
        confidence=0.7,
        queue_pressure=0.2,
        temperature=0.35,
        decision_latency=None,
        override_rate=None,
        mood_decision_gap=0.0,
        message_count=5,
        turn_count=3,
    )
    assert enrich_bucket_summary(scalars, theme_tags=[], message_count=5, turn_count=3) is None


def test_build_enrich_prompt_bounded():
    from llm.pulse_enrich import build_enrich_prompt

    scalars = BucketScalars(
        velocity_index=0.3,
        tension_index=0.4,
        frustration=0.2,
        fear=0.1,
        confidence=0.7,
        queue_pressure=0.2,
        temperature=0.35,
        decision_latency=None,
        override_rate=None,
        mood_decision_gap=0.0,
        message_count=5,
        turn_count=3,
    )
    previous = BucketScalars(
        velocity_index=0.2,
        tension_index=0.3,
        frustration=0.2,
        fear=0.1,
        confidence=0.6,
        queue_pressure=0.2,
        temperature=0.3,
        decision_latency=None,
        override_rate=None,
        mood_decision_gap=0.0,
        message_count=4,
        turn_count=2,
    )
    metrics = RawBucketMetrics(
        message_count=5,
        user_message_count=3,
        turn_count=3,
        msgs_per_minute=1.0,
        burst_max_per_minute=2.0,
        negative_sentiment_count=1,
        neutral_sentiment_count=1,
        positive_sentiment_count=1,
        sentiment_changes=1,
        disagreement_count=0,
        override_count=0,
        judge_turn_count=3,
        avg_judge_confidence=0.8,
        queue_pending_judge=0,
        queue_pending_mlflow=0,
        proposals_pending=0,
        tasks_confirmed=0,
        user_actions_count=0,
        avg_decision_latency_seconds=None,
        eval_events_count=0,
        theme_tags=["deploy"],
    )
    prompt = build_enrich_prompt(
        scalars,
        theme_tags=["deploy"],
        message_count=5,
        turn_count=3,
        previous=previous,
        metrics=metrics,
    )
    assert "deploy" in prompt
    assert "judge_sentiment=" in prompt
    assert "deltas_vs_prior=" in prompt
    assert len(prompt) < 900
