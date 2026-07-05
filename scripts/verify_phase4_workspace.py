#!/usr/bin/env python3
"""Workspace Phase 4 smoke — deployed app Phase 4 APIs + Lakebase aggregates.

Usage:
  set -a; [[ -f .env ]] && . ./.env; set +a
  export PREFLIGHT_LIVE=1
  uv run python scripts/verify_phase4_workspace.py

Stdout is intentionally minimal — no app URLs, tokens, experiment IDs, or hostnames.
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

from repositories.lakebase_connect import default_connection_factory  # noqa: E402
from verify_utils import deployed_app_url, require_preflight_live, say, workspace_token


def _check_phase4_api(app_url: str, token: str) -> None:
    import httpx

    base = app_url.rstrip("/")
    headers = {"x-forwarded-access-token": token}

    with httpx.Client(timeout=45.0) as client:
        health = client.get(f"{base}/api/eval/health", headers=headers)
        if health.status_code != 200:
            raise SystemExit(f"eval health api: http {health.status_code}")
        health_body = health.json()
        for key in (
            "queue_pending_judge",
            "routing_pending",
            "assignment_awaiting_user",
        ):
            if key not in health_body:
                raise SystemExit(f"eval health api: missing field {key}")

        review = client.get(f"{base}/api/review/turns?limit=5", headers=headers)
        if review.status_code != 200:
            raise SystemExit(f"review turns api: http {review.status_code}")
        review_body = review.json()
        if "turns" not in review_body or "total" not in review_body:
            raise SystemExit("review turns api: invalid payload shape")


def _check_lakebase_routing() -> None:
    with default_connection_factory()() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*)::int AS n
            FROM app.turn_routing
            """
        ).fetchone()
    assert row is not None
    if int(row["n"]) < 0:
        raise SystemExit("turn_routing count check failed")


def main() -> int:
    try:
        require_preflight_live()
    except SystemExit as exc:
        print(str(exc))
        return 1

    print("=== Phase 4 workspace verify ===")
    app_url = deployed_app_url()
    say("deployed app")

    os.environ.pop("LAKEBASE_DATABASE_URL", None)
    with default_connection_factory()() as conn:
        conn.execute("SELECT 1")
    say("lakebase oauth")

    _check_lakebase_routing()
    say("turn_routing readable")

    token = workspace_token()
    _check_phase4_api(app_url, token)
    say("eval health api")
    say("review turns api")

    print("=== Phase 4 workspace verify passed ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
