"""Shared leadership allowlist gate for sensitive dev/ops API routes."""

from __future__ import annotations

import logging
import os
import threading

from fastapi import Header, HTTPException, Request

logger = logging.getLogger(__name__)

# Serializes temporary SP env removal during OBO token validation (concurrent polls race otherwise).
_sp_env_lock = threading.Lock()

LEADERSHIP_USER_HEADER = "X-Leadership-User-Id"
FORWARDED_USER_TOKEN_HEADER = "x-forwarded-access-token"
PLATFORM_IDENTITY_HEADERS = (
    "x-forwarded-email",
    "x-forwarded-preferred-username",
    "x-forwarded-user",
)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def is_deployed_databricks_app() -> bool:
    """True when running as a Databricks App (not local uvicorn)."""
    if os.environ.get("DATABRICKS_APP_NAME"):
        return True
    # Apps inject SP OAuth client credentials; local profile dev typically does not.
    return bool(os.environ.get("DATABRICKS_CLIENT_ID"))


def is_apps_proxy_request(request: Request) -> bool:
    """Request came through the Databricks Apps reverse proxy."""
    if any(request.headers.get(name) for name in PLATFORM_IDENTITY_HEADERS):
        return True
    token = request.headers.get(FORWARDED_USER_TOKEN_HEADER)
    return bool(token and token.strip())


def resolve_databricks_host() -> str | None:
    """Workspace host for validating x-forwarded-access-token (Apps OBO)."""
    for key in ("DATABRICKS_HOST", "DATABRICKS_SERVER_HOSTNAME"):
        host = os.environ.get(key)
        if host and host.strip():
            host = host.strip().rstrip("/")
            if not host.startswith("http"):
                host = f"https://{host}"
            return host
    try:
        from databricks.sdk.core import Config

        host = Config().host
        if host:
            host = host.strip().rstrip("/")
            if not host.startswith("http"):
                host = f"https://{host}"
            return host
    except Exception:
        logger.debug("Config().host unavailable for leadership auth", exc_info=True)
    try:
        from repositories.lakebase_connect import workspace_client_for_runtime

        host = workspace_client_for_runtime().config.host
        if host:
            host = host.strip().rstrip("/")
            if not host.startswith("http"):
                host = f"https://{host}"
            return host
    except Exception:
        logger.debug("runtime workspace client host unavailable", exc_info=True)
    return None


def resolve_user_from_platform_headers(request: Request | None) -> str | None:
    """Viewer identity from Databricks Apps proxy headers (IdP-provided)."""
    if request is None:
        return None
    for header_name in PLATFORM_IDENTITY_HEADERS:
        value = request.headers.get(header_name)
        if value and value.strip():
            return value.strip()
    return None


def _workspace_client_for_user_token(host: str, token: str):
    """Workspace client scoped to OBO user token only — avoid app SP oauth env conflict."""
    import os

    from databricks.sdk import WorkspaceClient

    sp_env_keys = (
        "DATABRICKS_CLIENT_ID",
        "DATABRICKS_CLIENT_SECRET",
        "DATABRICKS_TOKEN",
    )
    with _sp_env_lock:
        saved = {key: os.environ.pop(key, None) for key in sp_env_keys}
        try:
            return WorkspaceClient(host=host, token=token)
        finally:
            for key, value in saved.items():
                if value is not None:
                    os.environ[key] = value


def resolve_user_from_forwarded_token(request: Request | None) -> str | None:
    """Validate x-forwarded-access-token and return the viewer email (OBO)."""
    if request is None:
        return None
    token = request.headers.get(FORWARDED_USER_TOKEN_HEADER)
    if not token or not token.strip():
        return None
    host = resolve_databricks_host()
    if not host:
        logger.warning("cannot validate forwarded access token: workspace host not configured")
        return None
    try:
        workspace = _workspace_client_for_user_token(host, token.strip())
        user_name = workspace.current_user.me().user_name
        return user_name.strip() if user_name else None
    except Exception:
        logger.debug("forwarded access token validation failed", exc_info=True)
        return None


def resolve_authenticated_viewer(request: Request) -> str | None:
    """Verified viewer — Apps proxy identity headers first, then validated OBO token."""
    apps_context = is_deployed_databricks_app() or is_apps_proxy_request(request)
    if apps_context:
        from_headers = resolve_user_from_platform_headers(request)
        if from_headers:
            return from_headers
    from_token = resolve_user_from_forwarded_token(request)
    if from_token:
        return from_token
    return None


def resolve_workspace_user_name() -> str | None:
    """Local CLI profile user — not the app service principal on Databricks Apps."""
    if is_deployed_databricks_app():
        return None
    try:
        from repositories.lakebase_connect import workspace_client_for_runtime

        return workspace_client_for_runtime().current_user.me().user_name
    except Exception:
        return None


def resolve_viewer_user_id(request: Request) -> str:
    """Verified viewer identity for /api/me."""
    viewer = resolve_authenticated_viewer(request)
    if viewer:
        return viewer
    profile_user = resolve_workspace_user_name()
    if profile_user:
        return profile_user
    if is_deployed_databricks_app() or is_apps_proxy_request(request):
        return "unknown"
    return "dev-user"


def _build_leadership_allowlist(request: Request) -> frozenset[str]:
    """Allowlist from LEADERSHIP_USER_IDS plus verified viewer when configured."""
    allowed = {
        part.strip()
        for part in os.environ.get("LEADERSHIP_USER_IDS", "").split(",")
        if part.strip()
    }
    if _env_bool("LEADERSHIP_ALLOW_WORKSPACE_USER", False):
        viewer = resolve_authenticated_viewer(request)
        if viewer:
            allowed.add(viewer)
        elif not is_deployed_databricks_app() and not is_apps_proxy_request(request):
            profile_user = resolve_workspace_user_name()
            if profile_user:
                allowed.add(profile_user)
    return frozenset(allowed)


def leadership_user_allowlist(*, request: Request | None = None) -> frozenset[str]:
    if request is None:
        request = Request({"type": "http", "headers": [], "method": "GET", "path": "/"})
    return _build_leadership_allowlist(request)


def is_leadership_eligible(request: Request, user_id: str) -> bool:
    """Whether user_id (from resolve_viewer_user_id) may use leadership-gated routes."""
    if not user_id:
        return False
    if user_id in {"unknown", "dev-user"} and (
        is_deployed_databricks_app() or is_apps_proxy_request(request)
    ):
        return False
    return user_id in _build_leadership_allowlist(request)


def leadership_header_fallback_allowed(request: Request) -> bool:
    """Test header allowed locally by default; denied on deployed Apps unless explicitly enabled."""
    apps_context = is_deployed_databricks_app() or is_apps_proxy_request(request)
    default = not apps_context
    return _env_bool("LEADERSHIP_ALLOW_HEADER", default)


def require_leadership_user(
    request: Request,
    x_leadership_user_id: str | None = Header(default=None, alias=LEADERSHIP_USER_HEADER),
) -> str:
    """Gate sensitive routes — verified Apps identity; local dev may use CLI profile or test header."""
    viewer = resolve_authenticated_viewer(request)
    allowed = _build_leadership_allowlist(request)
    if not allowed:
        raise HTTPException(status_code=503, detail="leadership allowlist is not configured")

    if viewer:
        if viewer in allowed:
            return viewer
        logger.info("leadership access denied for viewer=%s", viewer)
        raise HTTPException(status_code=403, detail="leadership access denied")

    apps_context = is_deployed_databricks_app() or is_apps_proxy_request(request)
    if apps_context:
        raise HTTPException(status_code=401, detail="leadership authentication required")

    profile_user = resolve_workspace_user_name()
    if profile_user and profile_user in allowed:
        return profile_user

    if (
        x_leadership_user_id
        and x_leadership_user_id.strip()
        and leadership_header_fallback_allowed(request)
    ):
        header_user = x_leadership_user_id.strip()
        if header_user in allowed:
            return header_user
        raise HTTPException(status_code=403, detail="leadership access denied")

    raise HTTPException(status_code=401, detail="leadership authentication required")
