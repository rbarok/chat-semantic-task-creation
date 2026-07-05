"""Run temperature integrator for one or more sessions."""

from __future__ import annotations

import logging
from datetime import datetime
from uuid import UUID

from datetime import datetime
from uuid import UUID

from repositories.pulse_temperature import PulseTemperatureRepository
from services.meaning_viewer import assert_automation_allowed
from services.pulse_events import PulseEventDraft, append_bucket_narrative_event, cluster_currents, detect_events
from services.pulse_integrator import BucketScalars, default_bucket_window, integrate_bucket, session_activity_bucket_window
from services.pulse_metrics import RawBucketMetrics

logger = logging.getLogger(__name__)


def _maybe_enrich_events(
    events: list[PulseEventDraft],
    *,
    scalars: BucketScalars,
    previous: BucketScalars | None,
    metrics: RawBucketMetrics,
    bucket_start: datetime,
) -> list[PulseEventDraft]:
    from llm.pulse_enrich import enrich_bucket_summary

    narrative = enrich_bucket_summary(
        scalars,
        theme_tags=metrics.theme_tags,
        message_count=scalars.message_count,
        turn_count=scalars.turn_count,
        previous=previous,
        metrics=metrics,
    )
    if not narrative:
        return events
    return append_bucket_narrative_event(
        events,
        narrative,
        scalars,
        bucket_start=bucket_start,
    )


def run_session_integrator(
    session_id: UUID,
    *,
    bucket_start: datetime | None = None,
    bucket_end: datetime | None = None,
    repo: PulseTemperatureRepository | None = None,
) -> bool:
    """Integrate latest bucket for session. Returns True if a bucket was written."""
    assert_automation_allowed("integrator")
    repository = repo or PulseTemperatureRepository()
    if bucket_start is None or bucket_end is None:
        activity_window = session_activity_bucket_window(session_id)
        if activity_window is not None:
            bucket_start, bucket_end = activity_window
        else:
            bucket_start, bucket_end = default_bucket_window(end=bucket_end)

    previous = repository.latest_bucket_scalars(session_id)
    scalars, metrics = integrate_bucket(session_id, bucket_start, bucket_end, previous)
    if scalars is None:
        logger.debug("session bucket skipped — insufficient evidence")
        return False

    repository.upsert_timeseries(session_id, bucket_start, bucket_end, scalars)
    events = detect_events(scalars, previous, metrics, bucket_start=bucket_start)
    events = _maybe_enrich_events(
        events,
        scalars=scalars,
        previous=previous,
        metrics=metrics,
        bucket_start=bucket_start,
    )
    repository.insert_events(session_id, events)
    currents = cluster_currents(session_id, metrics.theme_tags, now=bucket_end)
    repository.upsert_currents(session_id, currents)
    return True


def run_integrator_batch(*, limit: int = 20) -> int:
    """Process active sessions. Returns count of buckets written."""
    assert_automation_allowed("integrator")
    repo = PulseTemperatureRepository()
    session_ids = repo.sessions_with_activity(limit=limit)
    written = 0
    for session_id in session_ids:
        try:
            if run_session_integrator(session_id, repo=repo):
                written += 1
        except Exception:
            logger.warning("integrator failed for session", exc_info=True)
    return written
