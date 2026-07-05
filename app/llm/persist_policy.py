"""Persist policy for judge-flagged conversation analysis rows."""

from __future__ import annotations

from llm.judge_parser import JudgeResult

# Judge routing labels — mirrored in MLflow params/tags for LLM eval (not ML training).
ROUTE_JUDGE_DISABLED = "judge_disabled"
ROUTE_JUDGE_FAILED = "judge_failed"
ROUTE_MESSAGES_ONLY = "route_messages_only"
ROUTE_CONVERSATION_ANALYSIS = "route_conversation_analysis"
ROUTE_ANALYSIS_INSERT_FAILED = "route_analysis_insert_failed"


def should_persist_analysis(judge_result: JudgeResult) -> bool:
    """Return True when Backend may INSERT app.conversation_analysis (T25 policy)."""
    return judge_result.is_assignable_task


def resolve_judge_routing(
    *,
    judge_enabled: bool,
    judge_result: JudgeResult | None,
    lakebase_analysis_persisted: bool,
) -> str:
    """LLM-as-judge routing decision for MLflow + ops (Lakebase messages always logged separately)."""
    if not judge_enabled:
        return ROUTE_JUDGE_DISABLED
    if judge_result is None:
        return ROUTE_JUDGE_FAILED
    if lakebase_analysis_persisted:
        return ROUTE_CONVERSATION_ANALYSIS
    if judge_result.is_assignable_task:
        return ROUTE_ANALYSIS_INSERT_FAILED
    return ROUTE_MESSAGES_ONLY
