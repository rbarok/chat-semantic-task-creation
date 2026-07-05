#!/usr/bin/env python3
"""Batch sync Lakebase app.turn_routing metadata → UC analytics (Phase 4 — T67).

Metadata only — no message bodies. Computes assignment_source in Python before MERGE.

Usage:
  set -a; [[ -f .env ]] && . ./.env; set +a
  uv run python scripts/sync_turn_routing_to_uc.py [--dry-run] [--catalog dev_llm_chat]
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

if "__file__" in globals():
    _scripts = Path(__file__).resolve().parent
    if str(_scripts) not in sys.path:
        sys.path.insert(0, str(_scripts))

from bundle_paths import setup_script

setup_script()

from repositories.lakebase_connect import default_connection_factory
from services.review_assignment import compute_assignment_source
from uc_sync_utils import (
    DEFAULT_CATALOG,
    execute_merges,
    resolve_warehouse_id,
    sql_bool,
    sql_int,
    sql_str,
    sql_timestamp,
    utc_now,
)

logger = logging.getLogger(__name__)

UC_TABLE = "turn_routing_summary"

LAKEBASE_SELECT = """
SELECT
    tr.id::text AS routing_id,
    tr.session_id::text AS session_id,
    tr.turn_index,
    tr.judge_sentiment,
    tr.judge_assignable,
    tr.capture_proposed_task,
    tr.authoritative_decision,
    tr.user_action,
    tr.user_overrides_judge,
    tr.created_at,
    tr.updated_at,
    EXISTS (
        SELECT 1 FROM app.tasks t
        JOIN app.task_proposals p ON p.id = t.proposal_id
        WHERE p.session_id = tr.session_id
          AND p.message_id = tr.assistant_message_id
    ) AS has_confirmed_task
FROM app.turn_routing tr
ORDER BY tr.updated_at
"""


def build_merge_sql(*, catalog: str, row: dict[str, Any], synced_at: datetime) -> str:
    assignment = compute_assignment_source(
        user_action=row.get("user_action"),
        authoritative_decision=row["authoritative_decision"],
        capture_proposed_task=row["capture_proposed_task"],
        judge_assignable=row["judge_assignable"],
        has_confirmed_task=bool(row["has_confirmed_task"]),
    )
    using = (
        "SELECT "
        f"{sql_str(row['routing_id'])} AS routing_id, "
        f"{sql_str(row['session_id'])} AS session_id, "
        f"{sql_int(row['turn_index'])} AS turn_index, "
        f"{sql_str(row.get('judge_sentiment'))} AS judge_sentiment, "
        f"{sql_bool(row.get('judge_assignable'))} AS judge_assignable, "
        f"{sql_bool(row['capture_proposed_task'])} AS capture_proposed_task, "
        f"{sql_str(row['authoritative_decision'])} AS authoritative_decision, "
        f"{sql_str(row.get('user_action'))} AS user_action, "
        f"{sql_str(assignment)} AS assignment_source, "
        f"{sql_bool(row.get('user_overrides_judge'))} AS user_overrides_judge, "
        f"{sql_timestamp(row['created_at'])} AS created_at, "
        f"{sql_timestamp(row['updated_at'])} AS updated_at, "
        f"{sql_timestamp(synced_at)} AS synced_at"
    )
    target = f"{catalog}.analytics.{UC_TABLE}"
    return f"""
MERGE INTO {target} AS t
USING ({using}) AS s
ON t.routing_id = s.routing_id
WHEN MATCHED THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *
"""


def sync_turn_routing_to_uc(
    *,
    catalog: str = DEFAULT_CATALOG,
    dry_run: bool = False,
    warehouse_id: str | None = None,
) -> int:
    wh_id = warehouse_id or resolve_warehouse_id()

    with default_connection_factory()() as conn:
        rows = conn.execute(LAKEBASE_SELECT).fetchall()

    synced_at = utc_now()
    statements = [build_merge_sql(catalog=catalog, row=dict(row), synced_at=synced_at) for row in rows]

    if dry_run:
        logger.info("dry-run: would merge %s rows into %s.analytics.%s", len(statements), catalog, UC_TABLE)
        return len(statements)

    return execute_merges(statements=statements, warehouse_id=wh_id, dry_run=False)


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync turn_routing metadata to UC")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--catalog", default=os.environ.get("UC_DEV_CATALOG", DEFAULT_CATALOG))
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    count = sync_turn_routing_to_uc(catalog=args.catalog, dry_run=args.dry_run)
    print(f"synced_rows={count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
