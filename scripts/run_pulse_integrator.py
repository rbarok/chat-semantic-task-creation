#!/usr/bin/env python3
"""Run temperature integrator batch (Phase 5 — T78).

Usage:
  set -a; [[ -f .env ]] && . ./.env; set +a
  uv run python scripts/run_pulse_integrator.py [--limit 20] [--dry-run]
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

if "__file__" in globals():
    _scripts = Path(__file__).resolve().parent
    if str(_scripts) not in sys.path:
        sys.path.insert(0, str(_scripts))

from bundle_paths import setup_script

setup_script(bootstrap_env=True)

from services.meaning_viewer import assert_automation_allowed
from services.pulse_runner import run_integrator_batch

logger = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description="Temperature integrator batch job")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    try:
        assert_automation_allowed("integrator")
    except PermissionError:
        logger.error("integrator blocked by meaning viewer")
        return 1

    if args.dry_run:
        print("dry-run: integrator would process sessions")
        return 0

    written = run_integrator_batch(limit=max(1, args.limit))
    print(f"buckets_written: {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
