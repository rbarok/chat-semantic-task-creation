"""Refresh temperature buckets for sessions that changed since last integrator run."""

from __future__ import annotations

import logging
import os
from uuid import UUID

from repositories.pulse_temperature import PulseTemperatureRepository
from services.pulse_runner import run_session_integrator

logger = logging.getLogger(__name__)


def pulse_auto_refresh_enabled() -> bool:
    return os.environ.get("PULSE_AUTO_REFRESH", "1").strip().lower() in {"1", "true", "yes"}


def refresh_session_temperature(session_id: UUID) -> bool:
    """Integrate one session if it has chat activity. Returns True when a bucket was written."""
    try:
        return run_session_integrator(session_id)
    except Exception:
        logger.warning("temperature refresh failed for session", exc_info=True)
        return False


def refresh_stale_sessions(*, limit: int = 25) -> int:
    """Integrate sessions updated after their latest pulse bucket. Returns buckets written."""
    if not pulse_auto_refresh_enabled():
        return 0
    repo = PulseTemperatureRepository()
    session_ids = repo.sessions_needing_refresh(limit=limit)
    written = 0
    for session_id in session_ids:
        try:
            if run_session_integrator(session_id, repo=repo):
                written += 1
        except Exception:
            logger.warning("temperature stale refresh failed", exc_info=True)
    if written:
        logger.info("temperature refresh wrote buckets=%d checked=%d", written, len(session_ids))
    return written
