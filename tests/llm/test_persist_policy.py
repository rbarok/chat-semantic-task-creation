"""Tests for judge persist policy and routing."""

from __future__ import annotations

from llm.judge_parser import JudgeResult
from llm.persist_policy import (
    ROUTE_CONVERSATION_ANALYSIS,
    ROUTE_JUDGE_DISABLED,
    ROUTE_JUDGE_FAILED,
    ROUTE_MESSAGES_ONLY,
    resolve_judge_routing,
    should_persist_analysis,
)


def _judge(assignable: bool) -> JudgeResult:
    return JudgeResult(
        is_assignable_task=assignable,
        confidence=0.9,
        sentiment_polarity="neutral",
        themes=[],
        rationale="test",
        suggested_title=None,
    )


def test_should_persist_analysis():
    assert should_persist_analysis(_judge(True)) is True
    assert should_persist_analysis(_judge(False)) is False


def test_resolve_judge_routing():
    assert resolve_judge_routing(judge_enabled=False, judge_result=None, lakebase_analysis_persisted=False) == ROUTE_JUDGE_DISABLED
    assert resolve_judge_routing(judge_enabled=True, judge_result=None, lakebase_analysis_persisted=False) == ROUTE_JUDGE_FAILED
    assert (
        resolve_judge_routing(judge_enabled=True, judge_result=_judge(False), lakebase_analysis_persisted=False)
        == ROUTE_MESSAGES_ONLY
    )
    assert (
        resolve_judge_routing(judge_enabled=True, judge_result=_judge(True), lakebase_analysis_persisted=True)
        == ROUTE_CONVERSATION_ANALYSIS
    )
