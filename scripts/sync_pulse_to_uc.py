#!/usr/bin/env python3
"""Batch sync Lakebase pulse timeseries scalars → UC analytics (Phase 5 — T80).

Metadata only — no message bodies or event summary text.

Usage:
  set -a; [[ -f .env ]] && . ./.env; set +a
  uv run python scripts/sync_pulse_to_uc.py [--dry-run] [--catalog dev_llm_chat]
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
from services.session_ref import session_ref
from uc_sync_utils import (
    DEFAULT_CATALOG,
    execute_merges,
    resolve_warehouse_id,
    sql_int,
    sql_num,
    sql_timestamp,
    utc_now,
)

logger = logging.getLogger(__name__)

UC_TABLE = "pulse_temperature_summary"

LAKEBASE_SELECT = """
SELECT
    pt.session_id,
    pt.bucket_start,
    pt.bucket_end,
    pt.velocity_index,
    pt.tension_index,
    pt.frustration,
    pt.fear,
    pt.confidence,
    pt.queue_pressure,
    pt.temperature,
    pt.decision_latency,
    pt.override_rate,
    pt.mood_decision_gap,
    pt.message_count,
    pt.turn_count,
    (
        SELECT COUNT(*)::int
        FROM app.pulse_events pe
        WHERE pe.session_id = pt.session_id
          AND pe.bucket_start = pt.bucket_start
    ) AS event_count
FROM app.pulse_timeseries pt
ORDER BY pt.bucket_start
"""


def build_merge_sql(*, catalog: str, row: dict[str, Any], synced_at: datetime) -> str:
    ref = session_ref(row["session_id"])
    using = (
        "SELECT "
        f"'{ref}' AS session_ref, "
        f"{sql_timestamp(row['bucket_start'])} AS bucket_start, "
        f"{sql_timestamp(row['bucket_end'])} AS bucket_end, "
        f"{sql_num(row.get('velocity_index'))} AS velocity_index, "
        f"{sql_num(row.get('tension_index'))} AS tension_index, "
        f"{sql_num(row.get('frustration'))} AS frustration, "
        f"{sql_num(row.get('fear'))} AS fear, "
        f"{sql_num(row.get('confidence'))} AS confidence, "
        f"{sql_num(row.get('queue_pressure'))} AS queue_pressure, "
        f"{sql_num(row.get('temperature'))} AS temperature, "
        f"{sql_num(row.get('decision_latency'))} AS decision_latency, "
        f"{sql_num(row.get('override_rate'))} AS override_rate, "
        f"{sql_num(row.get('mood_decision_gap'))} AS mood_decision_gap, "
        f"{sql_int(row['message_count'])} AS message_count, "
        f"{sql_int(row['turn_count'])} AS turn_count, "
        f"{sql_int(row.get('event_count') or 0)} AS event_count, "
        f"{sql_timestamp(synced_at)} AS synced_at"
    )
    target = f"{catalog}.analytics.{UC_TABLE}"
    return f"""
MERGE INTO {target} AS t
USING ({using}) AS s
ON t.session_ref = s.session_ref AND t.bucket_start = s.bucket_start
WHEN MATCHED THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *
"""


def sync_pulse_to_uc(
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
    parser = argparse.ArgumentParser(description="Sync pulse temperature scalars to UC")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--catalog", default=os.environ.get("UC_DEV_CATALOG", DEFAULT_CATALOG))
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    count = sync_pulse_to_uc(catalog=args.catalog, dry_run=args.dry_run)
    print(f"synced_rows={count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
