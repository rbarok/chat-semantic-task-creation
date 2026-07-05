"""LLM endpoint and eval configuration — loaded from environment (no hardcoded secrets)."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class LLMConfig:
    endpoint_name: str
    profile: str = "DEFAULT"
    requests_per_minute: int = 30
    max_tokens: int = 1024
    temperature: float = 0.2
    timeout_seconds: float = 60.0

    @classmethod
    def from_env(cls) -> LLMConfig:
        endpoint = os.environ.get("LLM_SERVING_ENDPOINT_NAME")
        if not endpoint:
            raise ValueError("LLM_SERVING_ENDPOINT_NAME must be set")

        return cls(
            endpoint_name=endpoint,
            profile=os.environ.get("DATABRICKS_CONFIG_PROFILE", "DEFAULT"),
            requests_per_minute=int(os.environ.get("LLM_RATE_LIMIT_RPM", "30")),
            max_tokens=int(os.environ.get("LLM_MAX_TOKENS", "1024")),
            temperature=float(os.environ.get("LLM_TEMPERATURE", "0.2")),
            timeout_seconds=float(os.environ.get("LLM_TIMEOUT_SECONDS", "60")),
        )


@dataclass(frozen=True)
class EvalConfig:
    mlflow_enabled: bool
    mlflow_experiment_name: str
    judge_enabled: bool
    judge_endpoint_name: str | None

    @classmethod
    def from_env(cls, *, capture_endpoint: str | None = None) -> EvalConfig:
        mlflow_enabled = _env_bool("MLFLOW_ENABLED", False)
        judge_default = mlflow_enabled
        return cls(
            mlflow_enabled=mlflow_enabled,
            mlflow_experiment_name=os.environ.get(
                "MLFLOW_EXPERIMENT_NAME", "/Shared/llm_task_chat_eval"
            ),
            judge_enabled=_env_bool("JUDGE_ENABLED", judge_default),
            judge_endpoint_name=os.environ.get("JUDGE_SERVING_ENDPOINT_NAME")
            or capture_endpoint,
        )
