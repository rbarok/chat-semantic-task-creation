#!/usr/bin/env python3
"""Batch sync Lakebase app.conversation_analysis → UC analytics (Phase 2 — T37).

Dev-only. Reads judge-flagged rows from Lakebase (OAuth) and MERGEs into
dev_llm_chat.analytics.conversation_analysis. Classification tags are set at
UC table DDL (T36); this job copies structured fields only.

Usage:
  set -a; [[ -f .env ]] && . ./.env; set +a
  uv run python scripts/sync_analysis_to_uc.py [--dry-run] [--catalog dev_llm_chat]

Requires: DEV_WAREHOUSE_ID or DATABRICKS_WAREHOUSE_ID, Lakebase OAuth env vars.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

if "__file__" in globals():
    _scripts = Path(__file__).resolve().parent
    if str(_scripts) not in sys.path:
        sys.path.insert(0, str(_scripts))

from bundle_paths import setup_script

setup_script()

from databricks.sdk import WorkspaceClient

from repositories.lakebase_connect import default_connection_factory
from uc_sync_utils import (
    DEFAULT_CATALOG,
    execute_merge,
    resolve_catalog,
    resolve_warehouse_id,
    sql_bool,
    sql_decimal,
    sql_str,
    sql_themes,
    sql_timestamp,
    utc_now,
)

logger = logging.getLogger(__name__)

UC_TABLE = "conversation_analysis"
LAKEBASE_SELECT = """
SELECT
    id::text,
    session_id::text,
    user_message_id::text,
    assistant_message_id::text,
    user_content,
    assistant_content,
    is_assignable_task,
    confidence,
    sentiment_polarity,
    themes,
    rationale,
    suggested_title,
    mlflow_run_id,
    created_at
FROM app.conversation_analysis
ORDER BY created_at
"""


def build_merge_sql(*, catalog: str, row: dict[str, Any], synced_at: datetime) -> str:
    """Build a parameterized-safe MERGE for one analysis row (escaped literals)."""
    themes = row.get("themes") or []
    if isinstance(themes, str):
        themes = json.loads(themes)

    using = (
        "SELECT "
        f"{sql_str(row['id'])} AS id, "
        f"{sql_str(row['session_id'])} AS session_id, "
        f"{sql_str(row.get('user_message_id'))} AS user_message_id, "
        f"{sql_str(row.get('assistant_message_id'))} AS assistant_message_id, "
        f"{sql_str(row['user_content'])} AS user_content, "
        f"{sql_str(row['assistant_content'])} AS assistant_content, "
        f"{sql_bool(bool(row['is_assignable_task']))} AS is_assignable_task, "
        f"{sql_decimal(row['confidence'])} AS confidence, "
        f"{sql_str(row['sentiment_polarity'])} AS sentiment_polarity, "
        f"{sql_themes(themes)} AS themes, "
        f"{sql_str(row['rationale'])} AS rationale, "
        f"{sql_str(row.get('suggested_title'))} AS suggested_title, "
        f"{sql_str(row.get('mlflow_run_id'))} AS mlflow_run_id, "
        f"{sql_timestamp(row['created_at'])} AS created_at, "
        f"{sql_timestamp(synced_at)} AS synced_at"
    )

    target = f"{catalog}.analytics.{UC_TABLE}"
    return f"""
MERGE INTO {target} AS t
USING ({using}) AS s
ON t.id = s.id
WHEN MATCHED THEN UPDATE SET
    session_id = s.session_id,
    user_message_id = s.user_message_id,
    assistant_message_id = s.assistant_message_id,
    user_content = s.user_content,
    assistant_content = s.assistant_content,
    is_assignable_task = s.is_assignable_task,
    confidence = s.confidence,
    sentiment_polarity = s.sentiment_polarity,
    themes = s.themes,
    rationale = s.rationale,
    suggested_title = s.suggested_title,
    mlflow_run_id = s.mlflow_run_id,
    created_at = s.created_at,
    synced_at = s.synced_at
WHEN NOT MATCHED THEN INSERT (
    id, session_id, user_message_id, assistant_message_id,
    user_content, assistant_content, is_assignable_task, confidence,
    sentiment_polarity, themes, rationale, suggested_title,
    mlflow_run_id, created_at, synced_at
) VALUES (
    s.id, s.session_id, s.user_message_id, s.assistant_message_id,
    s.user_content, s.assistant_content, s.is_assignable_task, s.confidence,
    s.sentiment_polarity, s.themes, s.rationale, s.suggested_title,
    s.mlflow_run_id, s.created_at, s.synced_at
)
"""


def fetch_lakebase_rows() -> list[dict[str, Any]]:
    connect = default_connection_factory()
    with connect() as conn:
        rows = conn.execute(LAKEBASE_SELECT).fetchall()
    return list(rows)


def sync_analysis_to_uc(
    *,
    catalog: str,
    warehouse_id: str,
    workspace: WorkspaceClient | None = None,
    dry_run: bool = False,
) -> int:
    """Sync all Lakebase analysis rows to UC. Returns number of rows processed."""
    ws = workspace or WorkspaceClient(
        profile=os.environ.get("DATABRICKS_CONFIG_PROFILE", "DEFAULT")
    )
    rows = fetch_lakebase_rows()
    synced_at = utc_now()
    for row in rows:
        merge_sql = build_merge_sql(catalog=catalog, row=row, synced_at=synced_at)
        execute_merge(ws, warehouse_id=warehouse_id, sql=merge_sql, dry_run=dry_run)
    logger.info("synced %d row(s) to %s.analytics.%s", len(rows), catalog, UC_TABLE)
    return len(rows)


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Sync conversation_analysis Lakebase → UC")
    parser.add_argument("--catalog", default=None, help=f"UC catalog (default: {DEFAULT_CATALOG})")
    parser.add_argument("--dry-run", action="store_true", help="Build MERGE SQL without executing")
    args = parser.parse_args(list(argv) if argv is not None else None)

    count = sync_analysis_to_uc(
        catalog=resolve_catalog(args.catalog),
        warehouse_id=resolve_warehouse_id(),
        dry_run=args.dry_run,
    )
    print(f"sync complete: {count} row(s)")
    return 0


if __name__ == "__main__":
    rc = main()
    if rc:
        sys.exit(rc)
