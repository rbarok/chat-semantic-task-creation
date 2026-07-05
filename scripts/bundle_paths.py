"""Bundle repo paths + job env bootstrap for local CLI and serverless exec()."""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from uuid import UUID

logger = logging.getLogger(__name__)


def bundle_repo_root() -> Path:
    if "__file__" in globals():
        here = Path(__file__).resolve()
        return here.parent.parent if here.parent.name == "scripts" else here.parent

    cwd = Path.cwd().resolve()
    for candidate in (cwd, cwd.parent):
        if (candidate / "app" / "main.py").is_file():
            return candidate
        files_root = candidate / "files"
        if (files_root / "app" / "main.py").is_file():
            return files_root

    for entry in sys.path:
        if not entry:
            continue
        path = Path(entry).resolve()
        if (path / "app" / "main.py").is_file():
            return path
        if path.name == "files" and (path / "app" / "main.py").is_file():
            return path

    raise RuntimeError("cannot resolve bundle repo root")


def _load_job_env_file(config: Path) -> None:
    if not config.is_file():
        return
    try:
        payload = json.loads(config.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            for key, value in payload.items():
                if value is not None and not os.environ.get(str(key), "").strip():
                    os.environ[str(key)] = str(value)
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("job env config load failed (%s): %s", config.name, exc)


def setup_script(*, bootstrap_env: bool = False) -> Path:
    """Add scripts/app to sys.path; optionally load job_env.json."""
    root = bundle_repo_root()
    scripts = root / "scripts"
    app = root / "app"
    for path in (scripts, app):
        text = str(path)
        if text not in sys.path:
            sys.path.insert(0, text)
    if bootstrap_env:
        for name in ("job_env.defaults.json", "job_env.json"):
            _load_job_env_file(root / "config" / name)
    return root


def message_by_id(messages, message_id: UUID):
    for row in messages:
        if row.id == message_id:
            return row
    return None
