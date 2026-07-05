#!/usr/bin/env python3
"""One-time: tag workspace experiment as GenAI apps & agents (mlflow.experimentKind)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

if "__file__" in globals():
    _scripts = Path(__file__).resolve().parent
    if str(_scripts) not in sys.path:
        sys.path.insert(0, str(_scripts))

from bundle_paths import setup_script

setup_script()

from llm.mlflow_experiment import ensure_genai_experiment, experiment_id_from_env  # noqa: E402


def main() -> int:
    setup_script(bootstrap_env=True)
    import mlflow

    if not experiment_id_from_env() and not os.environ.get("MLFLOW_EXPERIMENT_NAME", "").strip():
        print("Set MLFLOW_EXPERIMENT_ID or MLFLOW_EXPERIMENT_NAME", file=sys.stderr)
        return 1

    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "databricks"))
    exp_id = ensure_genai_experiment(mlflow)
    print(f"GenAI experiment ready: {exp_id}")
    return 0


if __name__ == "__main__":
    rc = main()
    if rc:
        sys.exit(rc)
