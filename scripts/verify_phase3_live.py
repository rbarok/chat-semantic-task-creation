#!/usr/bin/env python3
"""Workspace Phase 3 smoke — deployed app + Lakebase OAuth + judge/MLflow workers.

Usage:
  set -a; [[ -f .env ]] && . ./.env; set +a
  export PREFLIGHT_LIVE=1 JUDGE_ENABLED=1 MLFLOW_ENABLED=1
  unset LAKEBASE_DATABASE_URL   # use OAuth, not stale local PAT URL
  uv run python scripts/verify_phase3_live.py

Stdout is intentionally minimal — no app URLs, experiment IDs, or hostnames.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

if "__file__" in globals():
    _scripts = Path(__file__).resolve().parent
    if str(_scripts) not in sys.path:
        sys.path.insert(0, str(_scripts))

from bundle_paths import setup_script

setup_script(bootstrap_env=True)

from llm.config import EvalConfig, LLMConfig  # noqa: E402
from mlflow_eval_from_lakebase import REQUIRED_TURN_PARAM_KEYS, run_once as run_sidecar_once  # noqa: E402
from repositories.lakebase_connect import default_connection_factory  # noqa: E402
from run_judge_worker import run_once as run_judge_once  # noqa: E402

_OPTIONAL_TURN_PARAM_KEYS = frozenset(
    {"judge_suggested_title", "task_input_title", "task_input_description", "judge_themes"}
)


def _require(name: str) -> None:
    if not os.environ.get(name, "").strip():
        raise SystemExit(f"Missing required env var: {name}")


def _say(label: str, ok: bool = True) -> None:
    print(f"{label}: {'ok' if ok else 'fail'}")


def _latest_mlflow_params(experiment_id: str) -> dict[str, str] | None:
    try:
        import mlflow
        from mlflow.tracking import MlflowClient

        mlflow.set_tracking_uri("databricks")
        runs = MlflowClient().search_runs(
            experiment_ids=[experiment_id],
            filter_string="tags.`mlflow.runKind` = 'llm_chat_turn'",
            max_results=1,
            order_by=["start_time DESC"],
        )
        return dict(runs[0].data.params) if runs else None
    except Exception as exc:
        print(f"mlflow lookup: fail ({type(exc).__name__})")
        return None


def _state_name(value: object | None) -> str | None:
    if value is None:
        return None
    enum_value = getattr(value, "value", None)
    if enum_value is not None:
        return str(enum_value)
    text = str(value)
    return text.rsplit(".", 1)[-1] if "." in text else text


def _check_deployed_app() -> None:
    from databricks.sdk import WorkspaceClient

    target = os.environ.get("BUNDLE_TARGET", "dev")
    app_name = os.environ.get("DATABRICKS_APP_NAME", f"llm-task-chat-{target}")
    profile = os.environ.get("DATABRICKS_CONFIG_PROFILE", "DEFAULT")
    app = WorkspaceClient(profile=profile).apps.get(name=app_name)
    if not app.url:
        raise SystemExit(f"deployed app not ready: {app_name} has no URL")

    compute_state = _state_name(getattr(getattr(app, "compute_status", None), "state", None))
    deployment = app.active_deployment
    deploy_state = _state_name(getattr(getattr(deployment, "status", None), "state", None))

    if compute_state in {"ACTIVE", "STARTING"} or deploy_state == "SUCCEEDED":
        return

    raise SystemExit(
        f"deployed app not ready: {app_name} "
        f"(compute={compute_state!r}, deployment={deploy_state!r})"
    )


def main() -> int:
    if os.environ.get("PREFLIGHT_LIVE") != "1":
        print("Set PREFLIGHT_LIVE=1 to run workspace verification")
        return 1

    _require("MLFLOW_EXPERIMENT_ID")
    _require("LLM_SERVING_ENDPOINT_NAME")
    experiment_id = os.environ["MLFLOW_EXPERIMENT_ID"].strip()

    print("=== Phase 3 workspace verify ===")
    _check_deployed_app()
    _say("deployed app")

    os.environ.pop("LAKEBASE_DATABASE_URL", None)
    with default_connection_factory()() as conn:
        conn.execute("SELECT 1")
    _say("lakebase oauth")

    if not EvalConfig.from_env(capture_endpoint=LLMConfig.from_env().endpoint_name).judge_enabled:
        print("judge config: fail (JUDGE_ENABLED required)")
        return 1
    _say("judge config")

    judge_processed = run_judge_once(limit=5)
    print(f"judge worker: processed={judge_processed}")

    sidecar_processed = run_sidecar_once(limit=5)
    print(f"mlflow sidecar: processed={sidecar_processed}")

    params = _latest_mlflow_params(experiment_id)
    if params is None:
        print("mlflow turn runs: fail")
        return 1

    if missing := REQUIRED_TURN_PARAM_KEYS - set(params.keys()):
        hard_missing = missing - _OPTIONAL_TURN_PARAM_KEYS
        if hard_missing:
            print(f"mlflow params: fail (missing {len(hard_missing)} required keys)")
            return 1

    print(f"mlflow params: ok ({len(params)} keys)")
    print("=== Phase 3 workspace verify passed ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
