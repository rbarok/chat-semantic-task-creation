"""Read-only MLflow GenAI experiment dashboard for the chat app UI."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from llm.mlflow_experiment import experiment_id_from_env, experiment_name_from_env
from llm.mlflow_logger import _configure_workspace_mlflow
from services.dev_features import mlflow_browser_enabled

logger = logging.getLogger(__name__)

DEFAULT_RUN_LIMIT = 40


@dataclass(frozen=True)
class ExperimentRunRow:
    run_id: str
    run_name: str
    status: str
    start_time_ms: int | None
    user_request_preview: str | None
    assistant_response_preview: str | None
    judge_routing: str | None
    capture_latency_ms: float | None
    judge_latency_ms: float | None
    judge_assignable: bool | None
    workspace_run_url: str | None


@dataclass(frozen=True)
class ExperimentDashboard:
    experiment_id: str
    experiment_name: str
    workspace_experiment_url: str | None
    run_count: int
    finished_count: int
    failed_count: int
    avg_capture_latency_ms: float | None
    runs: list[ExperimentRunRow]


def _workspace_host() -> str | None:
    for key in ("DATABRICKS_HOST", "DATABRICKS_SERVER_HOSTNAME"):
        raw = os.environ.get(key, "").strip()
        if raw:
            host = raw.rstrip("/")
            if not host.startswith("http"):
                host = f"https://{host}"
            return host
    try:
        from repositories.lakebase_connect import workspace_client_for_runtime

        host = workspace_client_for_runtime().config.host
        if host:
            host = host.strip().rstrip("/")
            if not host.startswith("http"):
                host = f"https://{host}"
            return host
    except Exception:
        logger.debug("workspace host unavailable for mlflow links", exc_info=True)
    return None


def _experiment_url(host: str | None, experiment_id: str) -> str | None:
    if not host:
        return None
    parsed = urlparse(host)
    base = f"{parsed.scheme}://{parsed.netloc}"
    return f"{base}/ml/experiments/{experiment_id}"


def _run_url(host: str | None, experiment_id: str, run_id: str) -> str | None:
    if not host:
        return None
    parsed = urlparse(host)
    base = f"{parsed.scheme}://{parsed.netloc}"
    return f"{base}/ml/experiments/{experiment_id}/runs/{run_id}"


def _param(params: dict[str, str], key: str) -> str | None:
    value = params.get(key)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _metric(metrics: dict[str, float], key: str) -> float | None:
    value = metrics.get(key)
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _bool_param(params: dict[str, str], key: str) -> bool | None:
    raw = _param(params, key)
    if raw is None:
        return None
    lowered = raw.lower()
    if lowered in {"true", "1", "yes"}:
        return True
    if lowered in {"false", "0", "no"}:
        return False
    return None


def _parse_run(
    run: Any,
    *,
    host: str | None,
    experiment_id: str,
) -> ExperimentRunRow:
    info = run.info
    data = run.data
    params = {key: str(value) for key, value in (data.params or {}).items()}
    metrics = {key: float(value) for key, value in (data.metrics or {}).items()}
    tags = data.tags or {}
    run_id = str(info.run_id)
    return ExperimentRunRow(
        run_id=run_id,
        run_name=str(info.run_name or run_id),
        status=str(info.status or "UNKNOWN"),
        start_time_ms=int(info.start_time) if info.start_time else None,
        user_request_preview=_param(params, "user_request"),
        assistant_response_preview=_param(params, "assistant_response"),
        judge_routing=_param(params, "judge_routing") or tags.get("llm.judge.routing"),
        capture_latency_ms=_metric(metrics, "llm.capture_latency_ms"),
        judge_latency_ms=_metric(metrics, "llm.judge_latency_ms"),
        judge_assignable=_bool_param(params, "judge_assignable"),
        workspace_run_url=_run_url(host, experiment_id, run_id),
    )


def fetch_experiment_dashboard(*, limit: int = DEFAULT_RUN_LIMIT) -> ExperimentDashboard:
    import mlflow

    if not _configure_workspace_mlflow(mlflow):
        raise RuntimeError("MLflow workspace tracking is not configured")

    client = mlflow.tracking.MlflowClient()
    configured_id = experiment_id_from_env()
    configured_name = experiment_name_from_env()

    if configured_id:
        experiment = client.get_experiment(configured_id)
    else:
        experiment = client.get_experiment_by_name(configured_name)
        if experiment is None:
            raise RuntimeError(f"MLflow experiment not found: {configured_name}")

    experiment_id = str(experiment.experiment_id)
    experiment_name = str(experiment.name or configured_name)
    host = _workspace_host()

    runs = client.search_runs(
        experiment_ids=[experiment_id],
        filter_string="tags.`mlflow.runKind` = 'llm_chat_turn'",
        order_by=["start_time DESC"],
        max_results=max(1, min(limit, 200)),
    )
    rows = [_parse_run(run, host=host, experiment_id=experiment_id) for run in runs]

    finished = sum(1 for row in rows if row.status == "FINISHED")
    failed = sum(1 for row in rows if row.status == "FAILED")
    capture_latencies = [row.capture_latency_ms for row in rows if row.capture_latency_ms is not None]
    avg_capture = (
        sum(capture_latencies) / len(capture_latencies) if capture_latencies else None
    )

    return ExperimentDashboard(
        experiment_id=experiment_id,
        experiment_name=experiment_name,
        workspace_experiment_url=_experiment_url(host, experiment_id),
        run_count=len(rows),
        finished_count=finished,
        failed_count=failed,
        avg_capture_latency_ms=round(avg_capture, 1) if avg_capture is not None else None,
        runs=rows,
    )
