"""GenAI experiment helpers — LLM eval UI (not classic ML experiment kind)."""

from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

GENAI_EXPERIMENT_KIND = "genai_development"
EXPERIMENT_KIND_TAG = "mlflow.experimentKind"


def experiment_id_from_env() -> str | None:
    raw = os.environ.get("MLFLOW_EXPERIMENT_ID", "").strip()
    return raw or None


def experiment_name_from_env() -> str:
    return os.environ.get("MLFLOW_EXPERIMENT_NAME", "/Shared/llm_task_chat_eval")


def mlflow_experiment_configured() -> bool:
    """True when an experiment ID or name is available for workspace logging."""
    if experiment_id_from_env():
        return True
    return bool(experiment_name_from_env().strip())


def bootstrap_workspace_mlflow() -> str:
    """Configure workspace tracking and activate the target GenAI experiment."""
    import mlflow

    from llm.mlflow_logger import _configure_workspace_mlflow

    if not _configure_workspace_mlflow(mlflow):
        raise RuntimeError("MLflow workspace tracking not configured")
    return ensure_genai_experiment(mlflow)


def ensure_genai_experiment(mlflow: Any) -> str:
    """Activate workspace experiment and ensure GenAI apps & agents kind tag."""
    experiment_id = experiment_id_from_env()
    experiment_name = experiment_name_from_env()
    if experiment_id:
        mlflow.set_experiment(experiment_id=experiment_id)
        active_id = experiment_id
    else:
        mlflow.set_experiment(experiment_name)
        experiment = mlflow.get_experiment_by_name(experiment_name)
        if experiment is None:
            raise RuntimeError(f"MLflow experiment not found: {experiment_name}")
        active_id = experiment.experiment_id

    client = mlflow.tracking.MlflowClient()
    tags = client.get_experiment(active_id).tags or {}
    if tags.get(EXPERIMENT_KIND_TAG) != GENAI_EXPERIMENT_KIND:
        client.set_experiment_tag(active_id, EXPERIMENT_KIND_TAG, GENAI_EXPERIMENT_KIND)
        logger.info("set %s=%s on experiment %s", EXPERIMENT_KIND_TAG, GENAI_EXPERIMENT_KIND, active_id)
    return active_id
