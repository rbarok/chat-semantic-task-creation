"""MLflow sidecar — poll Lakebase queue and log unified llm_chat_turn runs."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from uuid import UUID

from llm.config import EvalConfig
from llm.judge_parser import JudgeResult, SentimentPolarity
from llm.mlflow_logger import (
    CaptureTurnData,
    JudgeTurnData,
    build_llm_turn_artifact,
    build_llm_turn_params,
    log_chat_turn,
    log_direct_lane_event,
)
from llm.parser import ParseResult, TaskProposalDraft
from llm.persist_policy import ROUTE_JUDGE_DISABLED, ROUTE_JUDGE_FAILED
from repositories.conversation_analysis import ConversationAnalysisRepository
from repositories.messages import ChatMessageRow, MessageRepository
from repositories.turn_eval_events import TurnEvalEventRow, TurnEvalEventsRepository
from repositories.turn_eval_queue import TurnEvalQueueRepository, TurnEvalQueueRow
from repositories.turn_routing import TurnRoutingRepository, TurnRoutingRow

logger = logging.getLogger(__name__)

REQUIRED_TURN_PARAM_KEYS = frozenset(
    {
        "user_request",
        "assistant_response",
        "session_id",
        "turn_index",
        "judge_routing",
        "lakebase_messages_logged",
        "lakebase_analysis_routed",
        "capture_endpoint",
        "capture_has_task_proposal",
        "lakebase_user_message_id",
        "lakebase_assistant_message_id",
        "capture_proposed_task",
        "capture_judge_agreement",
        "judge_endpoint",
        "judge_assignable",
        "judge_confidence",
        "judge_sentiment",
        "judge_suggested_title",
        "judge_themes",
        "task_input_title",
        "task_input_description",
    }
)

_JUDGE_OPTIONAL = frozenset({ROUTE_JUDGE_FAILED, ROUTE_JUDGE_DISABLED})


@dataclass(frozen=True)
class _TurnLogContext:
    user_message: str
    assistant_message: str
    capture: CaptureTurnData
    parsed: ParseResult
    judge: JudgeTurnData | None
    judge_routing: str
    lakebase_analysis_persisted: bool
    user_action: str | None
    authoritative_decision: str | None
    capture_proposed_task: bool
    capture_judge_agreement: bool | None
    user_overrides_judge: bool | None


def _message_by_id(messages: list[ChatMessageRow], message_id: UUID) -> ChatMessageRow | None:
    for row in messages:
        if row.id == message_id:
            return row
    return None


def _build_judge(routing_row: TurnRoutingRow) -> JudgeTurnData | None:
    if routing_row.judge_assignable is None:
        return None
    sentiment: SentimentPolarity = (
        routing_row.judge_sentiment
        if routing_row.judge_sentiment in {"positive", "neutral", "negative"}
        else "neutral"
    )
    result = JudgeResult(
        is_assignable_task=routing_row.judge_assignable,
        confidence=routing_row.judge_confidence or 0.0,
        sentiment_polarity=sentiment,
        themes=list(routing_row.judge_themes or []),
        rationale=routing_row.judge_rationale or "n/a",
        suggested_title=routing_row.judge_suggested_title,
    )
    return JudgeTurnData(
        endpoint=routing_row.judge_endpoint or "unknown",
        raw_len=len(routing_row.judge_rationale or ""),
        prompt_tokens=None,
        completion_tokens=None,
        latency_ms=routing_row.judge_latency_ms or 0.0,
        result=result,
    )


def _prepare_turn(
    *,
    queue_row: TurnEvalQueueRow,
    routing_row: TurnRoutingRow,
    user_message: str,
    assistant_message: str,
) -> _TurnLogContext:
    judge_routing = queue_row.judge_routing or routing_row.judge_routing or ROUTE_JUDGE_FAILED
    judge = _build_judge(routing_row)
    if judge_routing not in _JUDGE_OPTIONAL and judge is None:
        raise RuntimeError(f"judge routing {judge_routing} requires judge fields in turn_routing")

    title = queue_row.capture_task_title or routing_row.capture_task_title
    description = queue_row.capture_task_description or routing_row.capture_task_description
    task_proposal = None
    if queue_row.capture_proposed_task or title:
        task_proposal = TaskProposalDraft(title=title or "", description=description)

    return _TurnLogContext(
        user_message=user_message,
        assistant_message=assistant_message,
        capture=CaptureTurnData(
            endpoint=queue_row.capture_endpoint or "unknown",
            raw_len=0,
            prompt_tokens=queue_row.capture_prompt_tokens,
            completion_tokens=queue_row.capture_completion_tokens,
            latency_ms=queue_row.capture_latency_ms or 0.0,
        ),
        parsed=ParseResult(assistant_message=assistant_message, task_proposal=task_proposal),
        judge=judge,
        judge_routing=judge_routing,
        lakebase_analysis_persisted=routing_row.analysis_id is not None,
        user_action=routing_row.user_action or None,
        authoritative_decision=(
            routing_row.authoritative_decision
            if routing_row.authoritative_decision != "pending"
            else None
        ),
        capture_proposed_task=routing_row.capture_proposed_task,
        capture_judge_agreement=routing_row.capture_judge_agreement,
        user_overrides_judge=routing_row.user_overrides_judge,
    )


def build_turn_eval_payload(
    *,
    queue_row: TurnEvalQueueRow,
    routing_row: TurnRoutingRow,
    user_message: str,
    assistant_message: str,
) -> tuple[dict[str, str], dict]:
    ctx = _prepare_turn(
        queue_row=queue_row,
        routing_row=routing_row,
        user_message=user_message,
        assistant_message=assistant_message,
    )
    params = build_llm_turn_params(
        session_id=queue_row.session_id,
        turn_index=queue_row.turn_index,
        user_message=ctx.user_message,
        assistant_message=ctx.assistant_message,
        capture=ctx.capture,
        parsed=ctx.parsed,
        judge=ctx.judge,
        judge_routing=ctx.judge_routing,
        lakebase_messages_logged=True,
        lakebase_analysis_persisted=ctx.lakebase_analysis_persisted,
        user_message_id=queue_row.user_message_id,
        assistant_message_id=queue_row.assistant_message_id,
        capture_proposed_task=ctx.capture_proposed_task,
        capture_judge_agreement=ctx.capture_judge_agreement,
        user_action=ctx.user_action,
        authoritative_decision=ctx.authoritative_decision,
        user_overrides_judge=ctx.user_overrides_judge,
    )
    artifact = build_llm_turn_artifact(
        user_message=ctx.user_message,
        assistant_message=ctx.assistant_message,
        capture=ctx.capture,
        parsed=ctx.parsed,
        judge=ctx.judge,
        judge_routing=ctx.judge_routing,
        lakebase_messages_logged=True,
        lakebase_analysis_persisted=ctx.lakebase_analysis_persisted,
        user_message_id=queue_row.user_message_id,
        assistant_message_id=queue_row.assistant_message_id,
    )
    return params, artifact


def process_queue_row(
    *,
    queue_row: TurnEvalQueueRow,
    message_repo: MessageRepository,
    routing_repo: TurnRoutingRepository,
    analysis_repo: ConversationAnalysisRepository,
    queue_repo: TurnEvalQueueRepository,
    eval_config: EvalConfig,
    log_turn=log_chat_turn,
) -> str | None:
    messages = message_repo.list_messages(queue_row.session_id)
    user_row = _message_by_id(messages, queue_row.user_message_id)
    assistant_row = _message_by_id(messages, queue_row.assistant_message_id)
    if user_row is None or assistant_row is None:
        raise RuntimeError("turn messages missing from Lakebase")

    routing_row = routing_repo.get_by_session_user_message(
        session_id=queue_row.session_id,
        user_message_id=queue_row.user_message_id,
    )
    if routing_row is None:
        raise RuntimeError("turn_routing row missing for queued turn")

    ctx = _prepare_turn(
        queue_row=queue_row,
        routing_row=routing_row,
        user_message=user_row.content,
        assistant_message=assistant_row.content,
    )
    run_id = log_turn(
        experiment_name=eval_config.mlflow_experiment_name,
        session_id=queue_row.session_id,
        turn_index=queue_row.turn_index,
        user_message=ctx.user_message,
        assistant_message=ctx.assistant_message,
        capture=ctx.capture,
        parsed=ctx.parsed,
        judge=ctx.judge,
        judge_enabled=True,
        lakebase_messages_logged=True,
        lakebase_analysis_persisted=ctx.lakebase_analysis_persisted,
        user_message_id=queue_row.user_message_id,
        assistant_message_id=queue_row.assistant_message_id,
        judge_routing_override=ctx.judge_routing,
        capture_proposed_task=ctx.capture_proposed_task,
        capture_judge_agreement=ctx.capture_judge_agreement,
        user_action=ctx.user_action,
        authoritative_decision=ctx.authoritative_decision,
        user_overrides_judge=ctx.user_overrides_judge,
    )
    if run_id is None:
        raise RuntimeError("mlflow log_chat_turn returned no run_id")

    queue_repo.mark_done(queue_id=queue_row.id, mlflow_run_id=run_id)
    routing_repo.set_mlflow_run_id(
        session_id=queue_row.session_id,
        user_message_id=queue_row.user_message_id,
        mlflow_run_id=run_id,
    )
    if routing_row.analysis_id is not None:
        analysis_repo.set_mlflow_run_id(
            session_id=queue_row.session_id,
            user_message_id=queue_row.user_message_id,
            mlflow_run_id=run_id,
        )
    return run_id


def process_eval_event(
    *,
    event_row: TurnEvalEventRow,
    events_repo: TurnEvalEventsRepository,
    eval_config: EvalConfig,
    log_event=log_direct_lane_event,
) -> str | None:
    run_id = log_event(
        experiment_name=eval_config.mlflow_experiment_name,
        event_type=event_row.event_type,
        session_id=event_row.session_id,
        user_action=event_row.user_action
        or (
            "accepted"
            if event_row.event_type == "task_confirmed"
            else "ignored"
            if event_row.event_type == "user_action_updated"
            else "rejected"
        ),
        authoritative_decision=event_row.authoritative_decision,
        user_overrides_judge=event_row.user_overrides_judge,
        turn_routing_id=event_row.turn_routing_id,
        task_id=event_row.task_id,
        proposal_id=event_row.proposal_id,
        user_message_id=event_row.user_message_id,
    )
    if run_id is None:
        raise RuntimeError("mlflow direct-lane event log returned no run_id")
    events_repo.mark_done(event_id=event_row.id, mlflow_run_id=run_id)
    return run_id


def run_once(
    *,
    limit: int = 10,
    dry_run: bool = False,
    queue_repo: TurnEvalQueueRepository | None = None,
    events_repo: TurnEvalEventsRepository | None = None,
    message_repo: MessageRepository | None = None,
    routing_repo: TurnRoutingRepository | None = None,
    analysis_repo: ConversationAnalysisRepository | None = None,
    eval_config: EvalConfig | None = None,
) -> int:
    if not dry_run:
        from llm.mlflow_experiment import bootstrap_workspace_mlflow

        bootstrap_workspace_mlflow()

    queue_repo = queue_repo or TurnEvalQueueRepository()
    events_repo = events_repo or TurnEvalEventsRepository()
    message_repo = message_repo or MessageRepository()
    routing_repo = routing_repo or TurnRoutingRepository()
    analysis_repo = analysis_repo or ConversationAnalysisRepository()
    eval_config = eval_config or EvalConfig.from_env()

    queue_rows = queue_repo.claim_pending_mlflow(limit=limit)
    if dry_run:
        return len(queue_rows)

    processed = 0
    for queue_row in queue_rows:
        try:
            process_queue_row(
                queue_row=queue_row,
                message_repo=message_repo,
                routing_repo=routing_repo,
                analysis_repo=analysis_repo,
                queue_repo=queue_repo,
                eval_config=eval_config,
            )
            processed += 1
        except Exception as exc:
            logger.exception("mlflow sidecar failed queue_id=%s", queue_row.id)
            queue_repo.mark_failed(queue_id=queue_row.id, error_message=str(exc))

    for event_row in events_repo.claim_pending(limit=limit):
        try:
            process_eval_event(
                event_row=event_row,
                events_repo=events_repo,
                eval_config=eval_config,
            )
            processed += 1
        except Exception as exc:
            logger.exception("mlflow sidecar failed event_id=%s", event_row.id)
            events_repo.mark_failed(event_id=event_row.id, error_message=str(exc))

    return processed
