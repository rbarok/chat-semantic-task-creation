"""MLflow LLM chat-turn logging — workspace GenAI eval (not ML training runs)."""

from __future__ import annotations

import hashlib
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from llm.judge_parser import JudgeResult, SentimentPolarity
from llm.mlflow_experiment import ensure_genai_experiment, mlflow_experiment_configured
from llm.parser import ParseResult
from llm.persist_policy import resolve_judge_routing

logger = logging.getLogger(__name__)

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bdapi[a-z0-9]+\b", re.IGNORECASE),
    re.compile(r"\bLAKEBASE_DATABASE_URL\b", re.IGNORECASE),
    re.compile(r"postgres(?:ql)?://[^\s]+", re.IGNORECASE),
)

DEFAULT_TRUNCATE_LEN = 500
# MLflow param value limit — use log_text for longer LLM payloads.
MLFLOW_PARAM_MAX_LEN = 500


@dataclass(frozen=True)
class CaptureTurnData:
    endpoint: str
    raw_len: int
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_ms: float


@dataclass(frozen=True)
class JudgeTurnData:
    endpoint: str
    raw_len: int
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_ms: float
    result: JudgeResult | None


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def redact_text(text: str, *, max_len: int = DEFAULT_TRUNCATE_LEN) -> str:
    """Truncate and scrub secret-shaped substrings before logging."""
    cleaned = text
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3] + "..."


def compute_agreement(capture_has_proposal: bool, judge_is_assignable: bool | None) -> float | None:
    if judge_is_assignable is None:
        return None
    return 1.0 if capture_has_proposal == judge_is_assignable else 0.0


def build_llm_turn_artifact(
    *,
    user_message: str,
    assistant_message: str,
    capture: CaptureTurnData,
    parsed: ParseResult,
    judge: JudgeTurnData | None,
    judge_routing: str,
    lakebase_messages_logged: bool,
    lakebase_analysis_persisted: bool,
    user_message_id: UUID | None,
    assistant_message_id: UUID | None,
) -> dict[str, Any]:
    artifact: dict[str, Any] = {
        "llm_turn": {
            "user_request": redact_text(user_message),
            "assistant_response": redact_text(assistant_message),
        },
        "lakebase": {
            "messages_logged": lakebase_messages_logged,
            "analysis_routed": lakebase_analysis_persisted,
            "user_message_id": str(user_message_id) if user_message_id else None,
            "assistant_message_id": str(assistant_message_id) if assistant_message_id else None,
        },
        "judge_routing": judge_routing,
        "capture": {
            "endpoint": capture.endpoint,
            "latency_ms": capture.latency_ms,
            "has_task_proposal": parsed.task_proposal is not None,
        },
    }
    if parsed.task_proposal is not None:
        artifact["task_input"] = {
            "title": parsed.task_proposal.title,
            "description": parsed.task_proposal.description,
        }
    if judge is not None and judge.result is not None:
        artifact["judge"] = {
            "endpoint": judge.endpoint,
            "latency_ms": judge.latency_ms,
            "is_assignable_task": judge.result.is_assignable_task,
            "confidence": judge.result.confidence,
            "sentiment_polarity": judge.result.sentiment_polarity,
            "themes": judge.result.themes,
            "rationale": redact_text(judge.result.rationale, max_len=300),
            "suggested_title": judge.result.suggested_title,
        }
    return artifact


def build_llm_turn_params(
    *,
    session_id: UUID,
    turn_index: int,
    user_message: str,
    assistant_message: str,
    capture: CaptureTurnData,
    parsed: ParseResult,
    judge: JudgeTurnData | None,
    judge_routing: str,
    lakebase_messages_logged: bool,
    lakebase_analysis_persisted: bool,
    user_message_id: UUID | None,
    assistant_message_id: UUID | None,
    capture_proposed_task: bool | None = None,
    capture_judge_agreement: bool | None = None,
    user_action: str | None = None,
    authoritative_decision: str | None = None,
    user_overrides_judge: bool | None = None,
) -> dict[str, str]:
    """Primary LLM eval params — visible in the MLflow Experiments UI."""
    has_proposal = parsed.task_proposal is not None
    params: dict[str, str] = {
        "user_request": redact_text(user_message, max_len=MLFLOW_PARAM_MAX_LEN),
        "assistant_response": redact_text(assistant_message, max_len=MLFLOW_PARAM_MAX_LEN),
        "session_id": str(session_id),
        "turn_index": str(turn_index),
        "judge_routing": judge_routing,
        "lakebase_messages_logged": "true" if lakebase_messages_logged else "false",
        "lakebase_analysis_routed": "true" if lakebase_analysis_persisted else "false",
        "capture_endpoint": capture.endpoint,
        "capture_has_task_proposal": "true" if has_proposal else "false",
    }
    if capture_proposed_task is not None:
        params["capture_proposed_task"] = "true" if capture_proposed_task else "false"
    if capture_judge_agreement is not None:
        params["capture_judge_agreement"] = "true" if capture_judge_agreement else "false"
    if user_action is not None:
        params["user_action"] = user_action
    if authoritative_decision is not None:
        params["authoritative_decision"] = authoritative_decision
    if user_overrides_judge is not None:
        params["user_overrides_judge"] = "true" if user_overrides_judge else "false"
    if user_message_id is not None:
        params["lakebase_user_message_id"] = str(user_message_id)
    if assistant_message_id is not None:
        params["lakebase_assistant_message_id"] = str(assistant_message_id)
    if parsed.task_proposal is not None:
        params["task_input_title"] = redact_text(parsed.task_proposal.title, max_len=MLFLOW_PARAM_MAX_LEN)
        if parsed.task_proposal.description:
            params["task_input_description"] = redact_text(
                parsed.task_proposal.description, max_len=MLFLOW_PARAM_MAX_LEN
            )
    if judge is not None:
        params["judge_endpoint"] = judge.endpoint
        if judge.result is not None:
            params["judge_assignable"] = "true" if judge.result.is_assignable_task else "false"
            params["judge_confidence"] = f"{judge.result.confidence:.4f}"
            params["judge_sentiment"] = judge.result.sentiment_polarity
            if judge.result.suggested_title:
                params["judge_suggested_title"] = redact_text(
                    judge.result.suggested_title, max_len=MLFLOW_PARAM_MAX_LEN
                )
            if judge.result.themes:
                params["judge_themes"] = redact_text(
                    ", ".join(judge.result.themes), max_len=MLFLOW_PARAM_MAX_LEN
                )
    return params


def build_llm_turn_tags(
    *,
    judge_routing: str,
    lakebase_analysis_persisted: bool,
    capture: CaptureTurnData,
    judge: JudgeTurnData | None,
) -> dict[str, str]:
    return {
        "mlflow.runKind": "llm_chat_turn",
        "llm.pipeline": "capture+judge+mlflow",
        "llm.judge.routing": judge_routing,
        "lakebase.scope": (
            "messages_and_analysis" if lakebase_analysis_persisted else "messages_only"
        ),
        "llm.capture.endpoint": capture.endpoint,
        "llm.judge.endpoint": judge.endpoint if judge else "",
    }


def _configure_workspace_mlflow(mlflow: Any) -> bool:
    """Point MLflow at workspace tracking only — never ./mlruns (AML.TA0010)."""
    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI", "databricks").strip() or "databricks"
    if tracking_uri.startswith("file:") or tracking_uri in {"", "./mlruns", "mlruns"}:
        logger.warning("MLFLOW_TRACKING_URI must be databricks; refusing local file store")
        return False

    if not os.environ.get("DATABRICKS_HOST"):
        try:
            from databricks.sdk.core import Config

            host = Config().host
            if host:
                os.environ["DATABRICKS_HOST"] = host
        except Exception:
            logger.debug("could not resolve DATABRICKS_HOST for mlflow", exc_info=True)

    mlflow.set_tracking_uri(tracking_uri)
    resolved = mlflow.get_tracking_uri()
    if resolved.startswith("file:"):
        logger.warning("mlflow tracking resolved to local file store; skipping turn log")
        return False
    return True


def _mlflow_log_timeout_seconds() -> float:
    raw = os.environ.get("MLFLOW_LOG_TIMEOUT_SECONDS", "20").strip()
    try:
        return max(1.0, float(raw))
    except ValueError:
        return 20.0


def _log_chat_turn_sync(
    mlflow: Any,
    *,
    experiment_name: str,
    session_id: UUID,
    turn_index: int,
    user_message: str,
    assistant_message: str,
    capture: CaptureTurnData,
    parsed: ParseResult,
    judge: JudgeTurnData | None,
    judge_enabled: bool,
    judge_routing: str,
    lakebase_messages_logged: bool,
    lakebase_analysis_persisted: bool,
    user_message_id: UUID | None,
    assistant_message_id: UUID | None,
    capture_proposed_task: bool | None = None,
    capture_judge_agreement: bool | None = None,
    user_action: str | None = None,
    authoritative_decision: str | None = None,
    user_overrides_judge: bool | None = None,
) -> str | None:
    ensure_genai_experiment(mlflow)
    logged_run_id: str | None = None
    request_preview = redact_text(user_message, max_len=200)
    response_preview = redact_text(assistant_message, max_len=200)

    @mlflow.trace(name="llm_turn_eval", span_type="CHAIN")
    def _traced_turn_log() -> str:
        nonlocal logged_run_id
        run_name = f"llm_turn_{session_id}_{turn_index}"
        with mlflow.start_run(run_name=run_name) as run:
            params = build_llm_turn_params(
                session_id=session_id,
                turn_index=turn_index,
                user_message=user_message,
                assistant_message=assistant_message,
                capture=capture,
                parsed=parsed,
                judge=judge,
                judge_routing=judge_routing,
                lakebase_messages_logged=lakebase_messages_logged,
                lakebase_analysis_persisted=lakebase_analysis_persisted,
                user_message_id=user_message_id,
                assistant_message_id=assistant_message_id,
                capture_proposed_task=capture_proposed_task,
                capture_judge_agreement=capture_judge_agreement,
                user_action=user_action,
                authoritative_decision=authoritative_decision,
                user_overrides_judge=user_overrides_judge,
            )
            mlflow.log_params(params)

            tags = build_llm_turn_tags(
                judge_routing=judge_routing,
                lakebase_analysis_persisted=lakebase_analysis_persisted,
                capture=capture,
                judge=judge,
            )
            for key, value in tags.items():
                if value:
                    mlflow.set_tag(key, value)

            llm_metrics: dict[str, float] = {"llm.capture_latency_ms": capture.latency_ms}
            if capture.prompt_tokens is not None:
                llm_metrics["llm.capture_prompt_tokens"] = float(capture.prompt_tokens)
            if capture.completion_tokens is not None:
                llm_metrics["llm.capture_completion_tokens"] = float(capture.completion_tokens)
            if judge is not None:
                llm_metrics["llm.judge_latency_ms"] = judge.latency_ms
                if judge.prompt_tokens is not None:
                    llm_metrics["llm.judge_prompt_tokens"] = float(judge.prompt_tokens)
                if judge.completion_tokens is not None:
                    llm_metrics["llm.judge_completion_tokens"] = float(judge.completion_tokens)
            mlflow.log_metrics(llm_metrics)

            mlflow.log_text(
                redact_text(user_message, max_len=8000),
                "llm/user_request.txt",
            )
            mlflow.log_text(
                redact_text(assistant_message, max_len=8000),
                "llm/assistant_response.txt",
            )

            artifact = build_llm_turn_artifact(
                user_message=user_message,
                assistant_message=assistant_message,
                capture=capture,
                parsed=parsed,
                judge=judge,
                judge_routing=judge_routing,
                lakebase_messages_logged=lakebase_messages_logged,
                lakebase_analysis_persisted=lakebase_analysis_persisted,
                user_message_id=user_message_id,
                assistant_message_id=assistant_message_id,
            )
            mlflow.log_dict(artifact, "llm/turn_eval.json")

            logged_run_id = run.info.run_id

        mlflow.update_current_trace(
            session_id=str(session_id),
            metadata={
                "turn_index": str(turn_index),
                "judge_routing": judge_routing,
                "pipeline": "capture+judge+mlflow",
                "mlflow_run_id": logged_run_id or "",
            },
            request_preview=request_preview,
            response_preview=response_preview,
        )
        # GenAI trace list uses span output as Response when preview is unset — return text, not run id.
        return response_preview

    _traced_turn_log()
    return logged_run_id


def log_chat_turn(
    *,
    experiment_name: str,
    session_id: UUID,
    turn_index: int,
    user_message: str,
    assistant_message: str,
    capture: CaptureTurnData,
    parsed: ParseResult,
    judge: JudgeTurnData | None = None,
    judge_enabled: bool = True,
    lakebase_messages_logged: bool = True,
    lakebase_analysis_persisted: bool = False,
    user_message_id: UUID | None = None,
    assistant_message_id: UUID | None = None,
    judge_routing_override: str | None = None,
    capture_proposed_task: bool | None = None,
    capture_judge_agreement: bool | None = None,
    user_action: str | None = None,
    authoritative_decision: str | None = None,
    user_overrides_judge: bool | None = None,
) -> str | None:
    """Log one LLM chat turn to workspace MLflow. Returns run_id or None on failure."""
    try:
        import mlflow
    except ImportError:
        logger.warning("mlflow not installed; skipping turn log")
        return None

    if not _configure_workspace_mlflow(mlflow):
        return None

    judge_result = judge.result if judge else None
    if judge_routing_override is not None:
        judge_routing = judge_routing_override
    else:
        judge_routing = resolve_judge_routing(
            judge_enabled=judge_enabled,
            judge_result=judge_result,
            lakebase_analysis_persisted=lakebase_analysis_persisted,
        )

    timeout_s = _mlflow_log_timeout_seconds()
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(
                _log_chat_turn_sync,
                mlflow,
                experiment_name=experiment_name,
                session_id=session_id,
                turn_index=turn_index,
                user_message=user_message,
                assistant_message=assistant_message,
                capture=capture,
                parsed=parsed,
                judge=judge,
                judge_enabled=judge_enabled,
                judge_routing=judge_routing,
                lakebase_messages_logged=lakebase_messages_logged,
                lakebase_analysis_persisted=lakebase_analysis_persisted,
                user_message_id=user_message_id,
                assistant_message_id=assistant_message_id,
                capture_proposed_task=capture_proposed_task,
                capture_judge_agreement=capture_judge_agreement,
                user_action=user_action,
                authoritative_decision=authoritative_decision,
                user_overrides_judge=user_overrides_judge,
            )
            return future.result(timeout=timeout_s)
    except FuturesTimeoutError:
        logger.warning("mlflow turn log timed out after %.0fs", timeout_s)
        return None
    except Exception as exc:
        logger.warning(
            "mlflow turn log failed: %s — %s",
            type(exc).__name__,
            redact_text(str(exc), max_len=200),
        )
        return None


def log_direct_lane_event(
    *,
    experiment_name: str,
    event_type: str,
    session_id: UUID,
    user_action: str,
    authoritative_decision: str,
    user_overrides_judge: bool | None = None,
    turn_routing_id: UUID | None = None,
    task_id: UUID | None = None,
    proposal_id: UUID | None = None,
    user_message_id: UUID | None = None,
) -> str | None:
    """Log user-authoritative Direct-lane outcome as a separate MLflow run."""
    try:
        import mlflow
    except ImportError:
        logger.warning("mlflow not installed; skipping direct-lane event log")
        return None

    if not _configure_workspace_mlflow(mlflow):
        return None

    run_kind = (
        "llm_task_confirmed"
        if event_type == "task_confirmed"
        else "llm_user_action_updated"
        if event_type == "user_action_updated"
        else "llm_task_rejected"
    )
    timeout_s = _mlflow_log_timeout_seconds()
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(
                _log_direct_lane_event_sync,
                mlflow,
                experiment_name=experiment_name,
                run_kind=run_kind,
                event_type=event_type,
                session_id=session_id,
                user_action=user_action,
                authoritative_decision=authoritative_decision,
                user_overrides_judge=user_overrides_judge,
                turn_routing_id=turn_routing_id,
                task_id=task_id,
                proposal_id=proposal_id,
                user_message_id=user_message_id,
            )
            return future.result(timeout=timeout_s)
    except FuturesTimeoutError:
        logger.warning("mlflow direct-lane event log timed out after %.0fs", timeout_s)
        return None
    except Exception as exc:
        logger.warning(
            "mlflow direct-lane event log failed: %s — %s",
            type(exc).__name__,
            redact_text(str(exc), max_len=200),
        )
        return None


def _log_direct_lane_event_sync(
    mlflow: Any,
    *,
    experiment_name: str,
    run_kind: str,
    event_type: str,
    session_id: UUID,
    user_action: str,
    authoritative_decision: str,
    user_overrides_judge: bool | None,
    turn_routing_id: UUID | None,
    task_id: UUID | None,
    proposal_id: UUID | None,
    user_message_id: UUID | None,
) -> str | None:
    ensure_genai_experiment(mlflow)
    logged_run_id: str | None = None
    response_preview = f"{event_type}: {authoritative_decision}"

    @mlflow.trace(name="llm_direct_lane_event", span_type="CHAIN")
    def _traced_event_log() -> str:
        nonlocal logged_run_id
        run_name = f"{run_kind}_{session_id}"
        with mlflow.start_run(run_name=run_name) as run:
            params: dict[str, str] = {
                "event_type": event_type,
                "session_id": str(session_id),
                "user_action": user_action,
                "authoritative_decision": authoritative_decision,
            }
            if user_overrides_judge is not None:
                params["user_overrides_judge"] = "true" if user_overrides_judge else "false"
            if turn_routing_id is not None:
                params["turn_routing_id"] = str(turn_routing_id)
            if task_id is not None:
                params["task_id"] = str(task_id)
            if proposal_id is not None:
                params["proposal_id"] = str(proposal_id)
            if user_message_id is not None:
                params["lakebase_user_message_id"] = str(user_message_id)
            mlflow.log_params(params)
            mlflow.set_tag("mlflow.runKind", run_kind)
            mlflow.set_tag("llm.pipeline", "direct+mlflow")
            logged_run_id = run.info.run_id

        mlflow.update_current_trace(
            session_id=str(session_id),
            metadata={
                "event_type": event_type,
                "user_action": user_action,
                "authoritative_decision": authoritative_decision,
                "mlflow_run_id": logged_run_id or "",
            },
            response_preview=response_preview,
        )
        return response_preview

    _traced_event_log()
    return logged_run_id


def log_judge_eval_trace(
    *,
    session_id: UUID,
    turn_index: int,
    user_message_id: UUID,
    user_message: str,
    assistant_message: str,
    judge_routing: str,
    judge_assignable: bool | None,
    judge_confidence: float | None,
    judge_rationale: str | None = None,
) -> str | None:
    """Log a GenAI trace when the async judge worker completes a turn."""
    if os.environ.get("MLFLOW_ENABLED", "").strip().lower() not in {"1", "true", "yes"}:
        return None
    if not mlflow_experiment_configured():
        return None

    try:
        import mlflow
    except ImportError:
        logger.warning("mlflow not installed; skipping judge trace")
        return None

    if not _configure_workspace_mlflow(mlflow):
        return None

    request_preview = redact_text(user_message, max_len=200)
    response_preview = redact_text(
        judge_rationale or assistant_message,
        max_len=200,
    )

    try:
        ensure_genai_experiment(mlflow)

        @mlflow.trace(name="judge_worker_turn", span_type="LLM")
        def _traced_judge() -> str:
            assignable = "unknown" if judge_assignable is None else str(judge_assignable).lower()
            confidence = "" if judge_confidence is None else f"{judge_confidence:.4f}"
            mlflow.log_params(
                {
                    "session_id": str(session_id),
                    "turn_index": str(turn_index),
                    "judge_routing": judge_routing,
                    "judge_assignable": assignable,
                    "judge_confidence": confidence,
                    "user_request": redact_text(user_message, max_len=MLFLOW_PARAM_MAX_LEN),
                    "assistant_response": redact_text(assistant_message, max_len=MLFLOW_PARAM_MAX_LEN),
                    "lakebase_user_message_id": str(user_message_id),
                }
            )
            mlflow.update_current_trace(
                session_id=str(session_id),
                metadata={
                    "turn_index": str(turn_index),
                    "judge_routing": judge_routing,
                    "lakebase_user_message_id": str(user_message_id),
                    "pipeline": "async-judge",
                },
                request_preview=request_preview,
                response_preview=response_preview,
            )
            return response_preview

        _traced_judge()
        return "judge-trace"
    except Exception as exc:
        logger.warning(
            "judge trace log failed: %s — %s",
            type(exc).__name__,
            redact_text(str(exc), max_len=200),
        )
        return None


# Backward-compatible alias for tests importing build_redacted_turn_artifact.
def build_redacted_turn_artifact(
    *,
    user_message: str,
    assistant_message: str,
    capture: CaptureTurnData,
    parsed: ParseResult,
    judge: JudgeTurnData | None,
    lakebase_persisted: bool,
) -> dict[str, Any]:
    judge_routing = resolve_judge_routing(
        judge_enabled=judge is not None,
        judge_result=judge.result if judge else None,
        lakebase_analysis_persisted=lakebase_persisted,
    )
    return build_llm_turn_artifact(
        user_message=user_message,
        assistant_message=assistant_message,
        capture=capture,
        parsed=parsed,
        judge=judge,
        judge_routing=judge_routing,
        lakebase_messages_logged=True,
        lakebase_analysis_persisted=lakebase_persisted,
        user_message_id=None,
        assistant_message_id=None,
    )
