#!/usr/bin/env python3
"""Apply a Lakebase SQL file (dev migrations — no secrets in stdout).

Usage:
  set -a; [[ -f .env ]] && . ./.env; set +a
  uv run python scripts/apply_lakebase_sql.py sql/lakebase/008_pulse_temperature.sql
  uv run python scripts/apply_lakebase_sql.py sql/lakebase/grants_app_role.sql
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path

if "__file__" in globals():
    _scripts = Path(__file__).resolve().parent
    if str(_scripts) not in sys.path:
        sys.path.insert(0, str(_scripts))

from bundle_paths import setup_script

setup_script(bootstrap_env=True)

from repositories.lakebase_connect import default_connection_factory

logger = logging.getLogger(__name__)

# Split on semicolons at end of line — safe for our migration files (no DO blocks in 008).
_STATEMENT_SPLIT = re.compile(r";\s*\n")


def _strip_leading_comments(sql: str) -> str:
    lines = []
    for line in sql.splitlines():
        if line.strip().startswith("--") and not lines:
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def _statements(sql_text: str) -> list[str]:
    parts = _STATEMENT_SPLIT.split(sql_text.strip())
    out: list[str] = []
    for part in parts:
        stmt = _strip_leading_comments(part)
        if not stmt:
            continue
        if not stmt.endswith(";"):
            stmt += ";"
        out.append(stmt)
    return out


def apply_sql_file(path: Path, *, dry_run: bool = False) -> int:
    if not path.is_file():
        raise FileNotFoundError(path)
    sql_text = path.read_text(encoding="utf-8")
    statements = _statements(sql_text)
    if dry_run:
        print(f"dry-run: would apply {len(statements)} statements from {path.name}")
        return len(statements)

    applied = 0
    with default_connection_factory()() as conn:
        for stmt in statements:
            conn.execute(stmt)
            applied += 1
        conn.commit()
    print(f"applied: {applied} statements from {path.name}")
    return applied


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply Lakebase SQL migration file")
    parser.add_argument("sql_file", type=Path, help="Path to .sql file under sql/lakebase/")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    path = args.sql_file
    if not str(path).startswith("sql/lakebase/") and "lakebase" not in str(path):
        logger.warning("expected sql/lakebase/*.sql path")

    try:
        apply_sql_file(path.resolve(), dry_run=args.dry_run)
    except Exception as exc:
        print(f"apply_failed: {type(exc).__name__}")
        print("hint: use databricks psql --project <project> -- -f <sqlfile>")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
