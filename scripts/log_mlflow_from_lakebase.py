#!/usr/bin/env python3
"""MLflow eval sidecar CLI — poll Lakebase and log workspace runs."""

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

setup_script()

from mlflow_eval_from_lakebase import run_once  # noqa: E402

logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="MLflow sidecar from Lakebase")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    setup_script(bootstrap_env=True)

    count = run_once(limit=args.limit, dry_run=args.dry_run)
    logger.info("mlflow sidecar processed %s row(s)", count)


if __name__ == "__main__":
    main()
