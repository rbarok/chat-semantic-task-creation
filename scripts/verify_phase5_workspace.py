#!/usr/bin/env python3
"""Workspace Phase 5 smoke — temperature tables + API shape.

Usage:
  set -a; [[ -f .env ]] && . ./.env; set +a
  export PREFLIGHT_LIVE=1
  uv run python scripts/verify_phase5_workspace.py

Stdout is intentionally minimal — no tokens, hostnames, or raw session IDs.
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

from verify_utils import say


def _check_pulse_tables() -> None:
    from repositories.lakebase_connect import default_connection_factory

    with default_connection_factory()() as conn:
        for table in (
            "app.pulse_timeseries",
            "app.pulse_events",
            "app.semantic_currents",
            "app.pulse_observations",
        ):
            conn.execute(f"SELECT 1 FROM {table} LIMIT 0")
    say("pulse_tables")


def _check_integrator_dry_run() -> None:
    from services.meaning_viewer import assert_automation_allowed

    assert_automation_allowed("integrator")
    say("meaning_viewer_integrator")


def _check_temperature_api_module() -> None:
    from services.dev_features import temperature_tab_enabled

    enabled = temperature_tab_enabled()
    say("temperature_api_module", ok=True)
    if not enabled:
        print("note: TEMPERATURE_TAB_ENABLED off — enable in app.yaml for UI")


def main() -> int:
    if os.environ.get("PREFLIGHT_LIVE", "").strip() not in {"1", "true", "yes"}:
        print("set PREFLIGHT_LIVE=1 for live checks")
        return 1

    try:
        _check_pulse_tables()
        _check_integrator_dry_run()
        _check_temperature_api_module()
    except Exception as exc:
        say("phase5_verify", ok=False)
        name = type(exc).__name__
        print(f"error: {name}")
        if name == "UndefinedTable":
            print("hint: apply sql/lakebase/008_pulse_temperature.sql with DDL-capable Lakebase role")
        elif name == "InsufficientPrivilege":
            print("hint: migration requires Lakebase admin/owner — not app OAuth role")
        return 1

    print("phase5: ok")
    print("note: leadership temperature API requires in-app proxy auth (CLI may 401)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
