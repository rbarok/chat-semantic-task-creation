"""Shared helpers for Lakebase → UC batch sync scripts."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any, Sequence

from databricks.sdk import WorkspaceClient

logger = logging.getLogger(__name__)

DEFAULT_CATALOG = "dev_llm_chat"


def sql_str(value: str | None) -> str:
    if value is None:
        return "NULL"
    return "'" + value.replace("'", "''") + "'"


def sql_bool(value: bool | None) -> str:
    if value is None:
        return "NULL"
    return "true" if value else "false"


def sql_int(value: int) -> str:
    return str(int(value))


def sql_decimal(value: Any) -> str:
    return str(float(value))


def sql_num(value: float | None) -> str:
    if value is None:
        return "NULL"
    return str(float(value))


def sql_timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return f"TIMESTAMP '{value.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}'"


def sql_themes(themes: Sequence[str]) -> str:
    if not themes:
        return "ARRAY()"
    parts = [sql_str(str(theme)) for theme in themes]
    return "ARRAY(" + ", ".join(parts) + ")"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def resolve_warehouse_id() -> str:
    wh = os.environ.get("DEV_WAREHOUSE_ID") or os.environ.get("DATABRICKS_WAREHOUSE_ID")
    if not wh:
        raise SystemExit("Set DEV_WAREHOUSE_ID or DATABRICKS_WAREHOUSE_ID")
    return wh


def resolve_catalog(explicit: str | None, *, default: str = DEFAULT_CATALOG) -> str:
    return explicit or os.environ.get("UC_DEV_CATALOG", default)


def execute_merge(
    workspace: WorkspaceClient,
    *,
    warehouse_id: str,
    sql: str,
    dry_run: bool = False,
) -> None:
    if dry_run:
        logger.info("dry-run merge (first 200 chars): %s...", sql[:200])
        return
    resp = workspace.statement_execution.execute_statement(
        warehouse_id=warehouse_id,
        statement=sql,
        wait_timeout="50s",
    )
    if resp.status and resp.status.error:
        raise RuntimeError(resp.status.error.message)


def execute_merges(
    *,
    statements: Sequence[str],
    warehouse_id: str,
    dry_run: bool = False,
    workspace: WorkspaceClient | None = None,
) -> int:
    if dry_run:
        return len(statements)
    client = workspace or WorkspaceClient(
        profile=os.environ.get("DATABRICKS_CONFIG_PROFILE", "DEFAULT")
    )
    for sql in statements:
        execute_merge(client, warehouse_id=warehouse_id, sql=sql, dry_run=False)
    return len(statements)
