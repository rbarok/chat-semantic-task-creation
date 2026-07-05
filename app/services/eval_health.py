"""Aggregated eval pipeline health — counts only, no IDs or URLs in responses."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from llm.mlflow_experiment import experiment_id_from_env
from llm.mlflow_logger import _configure_workspace_mlflow
from repositories.lakebase_connect import default_connection_factory
from services.dev_features import eval_health_enabled

logger = logging.getLogger(__name__)

# Mirrors scripts/mlflow_eval_from_lakebase.py — keep in sync for coverage checks.
_REQUIRED_TURN_PARAM_KEYS = frozenset(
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
    }
)
_OPTIONAL_TURN_PARAM_KEYS = frozenset(
    {"judge_suggested_title", "task_input_title", "task_input_description", "judge_themes"}
)


@dataclass(frozen=True)
class EvalHealthSnapshot:
    queue_pending_judge: int
    queue_pending_mlflow: int
    queue_done: int
    queue_failed: int
    routing_pending: int
    routing_user: int
    assignment_awaiting_user: int
    assignment_judge_flagged_only: int
    assignment_user_confirmed: int
    mlflow_turn_runs_sampled: int
    mlflow_required_param_coverage_pct: float | None
    mlflow_optional_missing_count: int


def _queue_counts() -> dict[str, int]:
    with default_connection_factory()() as conn:
        rows = conn.execute(
            """
            SELECT status, COUNT(*)::int AS n
            FROM app.turn_eval_queue
            GROUP BY status
            """
        ).fetchall()
    return {str(row["status"]): int(row["n"]) for row in rows}


def _routing_counts() -> tuple[int, int, int, int, int]:
    with default_connection_factory()() as conn:
        row = conn.execute(
            """
            SELECT
              COUNT(*) FILTER (WHERE authoritative_decision = 'pending')::int AS pending,
              COUNT(*) FILTER (WHERE authoritative_decision = 'user')::int AS user_dec,
              COUNT(*) FILTER (
                WHERE authoritative_decision = 'pending'
                  AND (capture_proposed_task OR judge_assignable IS TRUE)
              )::int AS awaiting,
              COUNT(*) FILTER (
                WHERE judge_assignable IS TRUE
                  AND user_action IS NULL
                  AND NOT EXISTS (
                    SELECT 1 FROM app.tasks t
                    JOIN app.task_proposals p ON p.id = t.proposal_id
                    WHERE p.session_id = turn_routing.session_id
                  )
              )::int AS judge_only,
              COUNT(*) FILTER (
                WHERE EXISTS (
                  SELECT 1 FROM app.tasks t
                  JOIN app.task_proposals p ON p.id = t.proposal_id
                  WHERE p.session_id = turn_routing.session_id
                    AND p.message_id = turn_routing.assistant_message_id
                )
              )::int AS user_tasks
            FROM app.turn_routing
            """
        ).fetchone()
    assert row is not None
    return (
        int(row["pending"]),
        int(row["user_dec"]),
        int(row["awaiting"]),
        int(row["judge_only"]),
        int(row["user_tasks"]),
    )


def _mlflow_param_coverage(*, sample_size: int = 5) -> tuple[int, float | None, int]:
    experiment_id = experiment_id_from_env()
    if not experiment_id:
        return 0, None, 0
    try:
        import mlflow
        from mlflow.tracking import MlflowClient

        if not _configure_workspace_mlflow(mlflow):
            return 0, None, 0
        runs = MlflowClient().search_runs(
            experiment_ids=[experiment_id],
            filter_string="tags.`mlflow.runKind` = 'llm_chat_turn'",
            max_results=max(1, min(sample_size, 20)),
            order_by=["start_time DESC"],
        )
        if not runs:
            return 0, None, 0
        required = _REQUIRED_TURN_PARAM_KEYS
        coverages: list[float] = []
        optional_missing = 0
        for run in runs:
            keys = set(run.data.params.keys())
            present = len(required & keys)
            coverages.append(present / len(required) * 100.0)
            optional_missing += len(_OPTIONAL_TURN_PARAM_KEYS - keys)
        avg = sum(coverages) / len(coverages)
        return len(runs), round(avg, 1), optional_missing
    except Exception:
        logger.debug("mlflow health sample failed", exc_info=True)
        return 0, None, 0


def fetch_eval_health() -> EvalHealthSnapshot:
    q = _queue_counts()
    pending, user_dec, awaiting, judge_only, user_tasks = _routing_counts()
    sampled, coverage, optional_missing = _mlflow_param_coverage()

    return EvalHealthSnapshot(
        queue_pending_judge=q.get("pending_judge", 0),
        queue_pending_mlflow=q.get("pending_mlflow", 0),
        queue_done=q.get("done", 0),
        queue_failed=q.get("failed", 0),
        routing_pending=pending,
        routing_user=user_dec,
        assignment_awaiting_user=awaiting,
        assignment_judge_flagged_only=judge_only,
        assignment_user_confirmed=user_tasks,
        mlflow_turn_runs_sampled=sampled,
        mlflow_required_param_coverage_pct=coverage,
        mlflow_optional_missing_count=optional_missing,
    )
