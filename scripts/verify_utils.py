"""Shared helpers for workspace smoke / verify scripts."""

from __future__ import annotations

import os


def say(label: str, ok: bool = True) -> None:
    print(f"{label}: {'ok' if ok else 'fail'}")


def require_env(name: str) -> None:
    if not os.environ.get(name, "").strip():
        raise SystemExit(f"Missing required env var: {name}")


def require_preflight_live() -> None:
    if os.environ.get("PREFLIGHT_LIVE", "").strip() not in {"1", "true", "yes"}:
        raise SystemExit("Set PREFLIGHT_LIVE=1 to run workspace verification")


def state_name(value: object | None) -> str | None:
    if value is None:
        return None
    enum_value = getattr(value, "value", None)
    if enum_value is not None:
        return str(enum_value)
    text = str(value)
    return text.rsplit(".", 1)[-1] if "." in text else text


def workspace_token() -> str:
    """Obtain viewer OAuth token via SDK — never print or log the value."""
    from databricks.sdk import WorkspaceClient

    profile = os.environ.get("DATABRICKS_CONFIG_PROFILE", "DEFAULT")
    config = WorkspaceClient(profile=profile).config
    headers = config.authenticate()
    authorization = headers.get("Authorization", "")
    if authorization.startswith("Bearer "):
        return authorization.removeprefix("Bearer ").strip()
    if config.token:
        return config.token.strip()
    raise SystemExit("workspace auth unavailable")


def deployed_app_url() -> str:
    from databricks.sdk import WorkspaceClient

    target = os.environ.get("BUNDLE_TARGET", "dev")
    app_name = os.environ.get("DATABRICKS_APP_NAME", f"llm-task-chat-{target}")
    profile = os.environ.get("DATABRICKS_CONFIG_PROFILE", "DEFAULT")
    app = WorkspaceClient(profile=profile).apps.get(name=app_name)
    if not app.url:
        raise SystemExit("deployed app not ready")

    compute_state = state_name(getattr(getattr(app, "compute_status", None), "state", None))
    deployment = app.active_deployment
    deploy_state = state_name(getattr(getattr(deployment, "status", None), "state", None))

    if compute_state in {"ACTIVE", "STARTING"} or deploy_state == "SUCCEEDED":
        return app.url

    raise SystemExit(
        f"deployed app not ready (compute={compute_state!r}, deployment={deploy_state!r})"
    )
