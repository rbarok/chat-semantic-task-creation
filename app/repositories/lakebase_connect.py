"""Lakebase Postgres connectivity — OAuth via workspace SDK (tokens never logged)."""

from __future__ import annotations

import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable

import psycopg
from databricks.sdk import WorkspaceClient
from psycopg import sql
from psycopg.rows import dict_row

ConnectionFactory = Callable[[], psycopg.Connection]

_REFRESH_MARGIN = timedelta(minutes=2)


class LakebaseConfigError(RuntimeError):
    """Missing or invalid Lakebase configuration."""


_runtime_client: WorkspaceClient | None = None
_runtime_client_lock = threading.Lock()


def workspace_client_for_runtime() -> WorkspaceClient:
    """Use app service principal on Databricks Apps; profile auth for local dev."""
    global _runtime_client
    with _runtime_client_lock:
        if _runtime_client is not None:
            return _runtime_client
        if os.environ.get("DATABRICKS_CLIENT_ID"):
            _runtime_client = WorkspaceClient()
        else:
            _runtime_client = WorkspaceClient(
                profile=os.environ.get("DATABRICKS_CONFIG_PROFILE", "DEFAULT")
            )
        return _runtime_client


def _as_utc_datetime(value: object) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
    if isinstance(value, str):
        text = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed
    return None


class _OAuthTokenCache:
    """In-memory OAuth token cache with refresh before expiry."""

    def __init__(self) -> None:
        self._token: str | None = None
        self._expire_at: datetime | None = None
        self._lock = threading.Lock()

    def get_token(self, workspace: WorkspaceClient, endpoint: str) -> str:
        with self._lock:
            now = datetime.now(timezone.utc)
            if self._token and self._expire_at and now < self._expire_at:
                return self._token

            credential = workspace.postgres.generate_database_credential(endpoint=endpoint)
            if not credential.token:
                raise LakebaseConfigError("Lakebase credential response missing token")

            self._token = credential.token
            expire_at = _as_utc_datetime(getattr(credential, "expire_time", None))
            if expire_at is not None:
                self._expire_at = expire_at - _REFRESH_MARGIN
            else:
                self._expire_at = now + timedelta(minutes=58)
            return self._token


_token_cache = _OAuthTokenCache()
_host_cache: dict[str, str] = {}
_host_lock = threading.Lock()


def resolve_lakebase_endpoint() -> str:
    """Resolve endpoint resource path from env (no network I/O)."""
    endpoint = os.environ.get("LAKEBASE_ENDPOINT", "").strip()
    if endpoint:
        return endpoint

    branch = os.environ.get("LAKEBASE_BRANCH_ID", "").strip().rstrip("/")
    if branch:
        return f"{branch}/endpoints/primary"

    raise LakebaseConfigError(
        "Lakebase not configured: set LAKEBASE_ENDPOINT or LAKEBASE_BRANCH_ID"
    )


def _postgres_database() -> str:
    return (
        os.environ.get("LAKEBASE_PG_DATABASE")
        or os.environ.get("PGDATABASE")
        or "databricks_postgres"
    )


def _postgres_session_role() -> str | None:
    role = os.environ.get("LAKEBASE_PG_ROLE", "").strip()
    return role or None


def _apply_session_role(conn: psycopg.Connection) -> None:
    """Assume least-privilege app role after OAuth login (AML.TA0012)."""
    role = _postgres_session_role()
    if not role:
        return
    conn.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(role)))


def _postgres_user(workspace: WorkspaceClient) -> str:
    explicit = os.environ.get("LAKEBASE_PG_USER") or os.environ.get("PGUSER")
    if explicit:
        return explicit

    user_name = workspace.current_user.me().user_name
    if not user_name:
        raise LakebaseConfigError("Could not resolve Lakebase Postgres user from workspace")
    return user_name


def _endpoint_host(workspace: WorkspaceClient, endpoint: str) -> str:
    with _host_lock:
        cached = _host_cache.get(endpoint)
        if cached:
            return cached

        resource = workspace.postgres.get_endpoint(name=endpoint)
        hosts = resource.status.hosts if resource.status else None
        host = hosts.host if hosts else None
        if not host:
            raise LakebaseConfigError("Lakebase endpoint host unavailable")

        _host_cache[endpoint] = host
        return host


def lakebase_oauth_connection_factory(
    *,
    workspace_client: WorkspaceClient | None = None,
    endpoint: str | None = None,
) -> ConnectionFactory:
    """Build a connection factory using workspace OAuth (Pattern 1 from Lakebase docs)."""
    workspace = workspace_client or workspace_client_for_runtime()
    endpoint_path = endpoint or resolve_lakebase_endpoint()

    def _connect() -> psycopg.Connection:
        host = os.environ.get("PGHOST", "").strip() or _endpoint_host(workspace, endpoint_path)
        token = _token_cache.get_token(workspace, endpoint_path)
        conn = psycopg.connect(
            host=host,
            port=int(os.environ.get("PGPORT", "5432")),
            dbname=_postgres_database(),
            user=_postgres_user(workspace),
            password=token,
            sslmode=os.environ.get("PGSSLMODE", "require"),
            row_factory=dict_row,
        )
        _apply_session_role(conn)
        return conn

    return _connect


def default_connection_factory() -> ConnectionFactory:
    """Prefer OAuth; optional LAKEBASE_DATABASE_URL for legacy local static URL only."""
    database_url = os.environ.get("LAKEBASE_DATABASE_URL", "").strip()
    if database_url:

        def _connect_static() -> psycopg.Connection:
            conn = psycopg.connect(database_url, row_factory=dict_row)
            _apply_session_role(conn)
            return conn

        return _connect_static

    return lakebase_oauth_connection_factory()
