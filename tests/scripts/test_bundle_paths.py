"""Tests for bundle path resolution used by serverless job scripts."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "bundle_paths.py"
_spec = importlib.util.spec_from_file_location("bundle_paths", _SCRIPT)
assert _spec and _spec.loader
bundle_paths = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bundle_paths)


def test_bundle_repo_root_from_file():
    root = bundle_paths.bundle_repo_root()
    assert (root / "app" / "main.py").is_file()
    assert (root / "scripts" / "run_judge_worker.py").is_file()


def test_setup_script_adds_app_to_path():
    bundle_paths.setup_script()
    assert str(bundle_paths.bundle_repo_root() / "app") in __import__("sys").path


def test_setup_script_bootstrap_loads_defaults(monkeypatch, tmp_path):
    monkeypatch.delenv("LLM_SERVING_ENDPOINT_NAME", raising=False)
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "job_env.defaults.json").write_text(
        '{"LLM_SERVING_ENDPOINT_NAME": "test-endpoint"}', encoding="utf-8"
    )
    monkeypatch.setattr(bundle_paths, "bundle_repo_root", lambda: tmp_path)
    bundle_paths.setup_script(bootstrap_env=True)
    import os

    assert os.environ.get("LLM_SERVING_ENDPOINT_NAME") == "test-endpoint"

