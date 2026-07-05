"""Leadership Temperature API — aggregates only, redacted session refs."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from api.deps import get_message_repository, get_pulse_repository
from api.leadership_auth import require_leadership_user
from repositories.messages import MessageRepository
from repositories.pulse_temperature import PulseTemperatureRepository
from services.dev_features import temperature_tab_enabled
from services.pulse_dimensions import (
    CHART_DIMENSION_KEYS,
    PULSE_CATEGORIES,
    company_posture,
    dimension_catalog,
)
from services.pulse_refresh import refresh_session_temperature, refresh_stale_sessions
from services.session_ref import (
    AGGREGATE_SESSION_LABEL,
    AGGREGATE_SESSION_REF,
    is_aggregate_session_ref,
    session_ref as make_session_ref,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/temperature", tags=["temperature"])


class SessionSummaryOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_ref: str = Field(description="Opaque session reference")
    session_label: str
    updated_at: datetime
    temperature: float | None
    tension_index: float | None


class TimeseriesPointOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bucket_start: datetime
    bucket_end: datetime
    velocity_index: float | None
    tension_index: float | None
    frustration: float | None
    fear: float | None
    confidence: float | None
    queue_pressure: float | None
    temperature: float | None
    message_count: int
    turn_count: int


class EfficiencyOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_latency: float | None
    override_rate: float | None
    mood_decision_gap: float | None


class EventOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_at: datetime
    event_type: str
    summary: str
    dimension: str | None
    delta: float | None
    suggestion_kind: str | None


class CurrentOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    summary: str | None
    concept_tags: list[str]
    status: str
    turn_count: int
    linked_task_count: int
    last_seen_at: datetime


class SeriesPageOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_ref: str
    session_label: str
    points: list[TimeseriesPointOut]
    efficiency: EfficiencyOut


class DimensionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    label: str
    category: str
    category_label: str
    description: str
    leadership_use: str
    format: str
    status: str
    source_fields: list[str]


class DimensionsPageOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    categories: dict[str, str]
    dimensions: list[DimensionOut]
    chart_keys: list[str]


class CompanySentimentOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_count: int
    active_theme_count: int
    posture: str
    summary: str
    updated_at: datetime | None
    averages: dict[str, float | None]


def _ensure_enabled() -> None:
    if not temperature_tab_enabled():
        raise HTTPException(status_code=403, detail="temperature tab is disabled")


def _session_label(title: str | None) -> str:
    cleaned = (title or "").strip()
    return cleaned if cleaned else "Untitled session"


def _efficiency_from_scalars(latest) -> EfficiencyOut:
    if latest is None:
        return EfficiencyOut(
            decision_latency=None,
            override_rate=None,
            mood_decision_gap=None,
        )
    return EfficiencyOut(
        decision_latency=latest.decision_latency,
        override_rate=latest.override_rate,
        mood_decision_gap=latest.mood_decision_gap,
    )


def _resolve_session(repo: PulseTemperatureRepository, ref: str):
    if is_aggregate_session_ref(ref):
        return None, AGGREGATE_SESSION_LABEL
    session_id = repo.resolve_session_id(ref)
    if session_id is None:
        raise HTTPException(status_code=404, detail="session not found")
    title = repo.get_session_title(session_id)
    return session_id, _session_label(title)


def _timeseries_point_out(point) -> TimeseriesPointOut:
    return TimeseriesPointOut(
        bucket_start=point.bucket_start,
        bucket_end=point.bucket_end,
        velocity_index=point.velocity_index,
        tension_index=point.tension_index,
        frustration=point.frustration,
        fear=point.fear,
        confidence=point.confidence,
        queue_pressure=point.queue_pressure,
        temperature=point.temperature,
        message_count=point.message_count,
        turn_count=point.turn_count,
    )


def _company_sentiment_summary_text(posture: str, session_count: int, theme_count: int) -> str:
    if posture == "gathering":
        return "Company sentiment is still gathering — chat activity will populate regulated buckets."
    if posture == "steady":
        return (
            f"Across {session_count} active conversation arcs, sentiment reads steady. "
            f"{theme_count} themes are in motion."
        )
    if posture == "strained":
        return (
            f"Across {session_count} conversation arcs, tension or frustration is elevated. "
            "Review before pushing throughput."
        )
    if posture == "elevated":
        return (
            f"Across {session_count} arcs, semantic tension is rising with {theme_count} active themes. "
            "Leadership check-ins may help."
        )
    return (
        f"Mixed signals across {session_count} conversation arcs and {theme_count} themes — "
        "drill into sessions below."
    )


@router.get("/dimensions", response_model=DimensionsPageOut)
def get_temperature_dimensions(
    _user: Annotated[str, Depends(require_leadership_user)],
) -> DimensionsPageOut:
    _ensure_enabled()
    return DimensionsPageOut(
        categories=PULSE_CATEGORIES,
        dimensions=[DimensionOut(**row) for row in dimension_catalog()],
        chart_keys=list(CHART_DIMENSION_KEYS),
    )


@router.get("/sentiment", response_model=CompanySentimentOut)
def get_company_sentiment(
    _user: Annotated[str, Depends(require_leadership_user)],
    repo: Annotated[PulseTemperatureRepository, Depends(get_pulse_repository)],
) -> CompanySentimentOut:
    _ensure_enabled()
    try:
        refresh_stale_sessions(limit=25)
        summary = repo.company_sentiment_summary()
    except Exception:
        logger.warning("company sentiment fetch failed", exc_info=True)
        raise HTTPException(status_code=502, detail="failed to load company sentiment") from None

    if summary is None:
        return CompanySentimentOut(
            session_count=0,
            active_theme_count=0,
            posture="gathering",
            summary=_company_sentiment_summary_text("gathering", 0, 0),
            updated_at=None,
            averages={},
        )

    averages = {
        "temperature": summary.temperature,
        "tension_index": summary.tension_index,
        "velocity_index": summary.velocity_index,
        "frustration": summary.frustration,
        "fear": summary.fear,
        "confidence": summary.confidence,
        "queue_pressure": summary.queue_pressure,
    }
    posture = company_posture(
        temperature=summary.temperature,
        tension=summary.tension_index,
        frustration=summary.frustration,
        confidence=summary.confidence,
    )
    return CompanySentimentOut(
        session_count=summary.session_count,
        active_theme_count=summary.active_theme_count,
        posture=posture,
        summary=_company_sentiment_summary_text(
            posture, summary.session_count, summary.active_theme_count
        ),
        updated_at=summary.updated_at,
        averages=averages,
    )


@router.get("/sessions", response_model=list[SessionSummaryOut])
def list_temperature_sessions(
    _user: Annotated[str, Depends(require_leadership_user)],
    repo: Annotated[PulseTemperatureRepository, Depends(get_pulse_repository)],
) -> list[SessionSummaryOut]:
    _ensure_enabled()
    try:
        refresh_stale_sessions(limit=25)
        rows = repo.list_sessions_with_pulse()
    except Exception:
        logger.warning("temperature sessions fetch failed", exc_info=True)
        raise HTTPException(status_code=502, detail="failed to load sessions") from None

    aggregate = repo.aggregate_session_summary()
    summaries = [
        SessionSummaryOut(
            session_ref=AGGREGATE_SESSION_REF,
            session_label=AGGREGATE_SESSION_LABEL,
            updated_at=aggregate.updated_at
            if aggregate
            else (rows[0].updated_at if rows else datetime.now(timezone.utc)),
            temperature=aggregate.latest_temperature if aggregate else None,
            tension_index=aggregate.latest_tension if aggregate else None,
        )
    ]
    summaries.extend(
        SessionSummaryOut(
            session_ref=make_session_ref(row.session_id),
            session_label=_session_label(row.title),
            updated_at=row.updated_at,
            temperature=row.latest_temperature,
            tension_index=row.latest_tension,
        )
        for row in rows
    )
    return summaries


@router.get("/sessions/{session_ref}/series", response_model=SeriesPageOut)
def get_temperature_series(
    session_ref: str,
    _user: Annotated[str, Depends(require_leadership_user)],
    repo: Annotated[PulseTemperatureRepository, Depends(get_pulse_repository)],
) -> SeriesPageOut:
    _ensure_enabled()
    session_id, label = _resolve_session(repo, session_ref)
    try:
        if session_id is None:
            points = repo.list_aggregate_timeseries()
            latency, override, gap = repo.aggregate_efficiency()
            efficiency = EfficiencyOut(
                decision_latency=latency,
                override_rate=override,
                mood_decision_gap=gap,
            )
        else:
            refresh_session_temperature(session_id)
            points = repo.list_timeseries(session_id)
            latest = repo.latest_bucket_scalars(session_id)
            efficiency = _efficiency_from_scalars(latest)
    except Exception:
        logger.warning("temperature series fetch failed", exc_info=True)
        raise HTTPException(status_code=502, detail="failed to load series") from None

    return SeriesPageOut(
        session_ref=session_ref,
        session_label=label,
        points=[_timeseries_point_out(p) for p in points],
        efficiency=efficiency,
    )


@router.get("/sessions/{session_ref}/events", response_model=list[EventOut])
def get_temperature_events(
    session_ref: str,
    _user: Annotated[str, Depends(require_leadership_user)],
    repo: Annotated[PulseTemperatureRepository, Depends(get_pulse_repository)],
) -> list[EventOut]:
    _ensure_enabled()
    session_id, _label = _resolve_session(repo, session_ref)
    try:
        if session_id is None:
            events = repo.list_aggregate_events()
        else:
            events = repo.list_events(session_id)
    except Exception:
        logger.warning("temperature events fetch failed", exc_info=True)
        raise HTTPException(status_code=502, detail="failed to load events") from None
    return [
        EventOut(
            event_at=e.event_at,
            event_type=e.event_type,
            summary=e.summary,
            dimension=e.dimension,
            delta=e.delta,
            suggestion_kind=e.suggestion_kind,
        )
        for e in events
    ]


@router.get("/sessions/{session_ref}/currents", response_model=list[CurrentOut])
def get_temperature_currents(
    session_ref: str,
    _user: Annotated[str, Depends(require_leadership_user)],
    repo: Annotated[PulseTemperatureRepository, Depends(get_pulse_repository)],
) -> list[CurrentOut]:
    _ensure_enabled()
    session_id, _label = _resolve_session(repo, session_ref)
    try:
        if session_id is None:
            currents = repo.list_aggregate_currents()
        else:
            currents = repo.list_currents(session_id)
    except Exception:
        logger.warning("temperature currents fetch failed", exc_info=True)
        raise HTTPException(status_code=502, detail="failed to load currents") from None
    return [
        CurrentOut(
            title=c.title,
            summary=c.summary,
            concept_tags=c.concept_tags,
            status=c.status,
            turn_count=c.turn_count,
            linked_task_count=c.linked_task_count,
            last_seen_at=c.last_seen_at,
        )
        for c in currents
    ]


@router.get("/sessions/{session_ref}/efficiency", response_model=EfficiencyOut)
def get_temperature_efficiency(
    session_ref: str,
    _user: Annotated[str, Depends(require_leadership_user)],
    repo: Annotated[PulseTemperatureRepository, Depends(get_pulse_repository)],
) -> EfficiencyOut:
    _ensure_enabled()
    if is_aggregate_session_ref(session_ref):
        latency, override, gap = repo.aggregate_efficiency()
        return EfficiencyOut(
            decision_latency=latency,
            override_rate=override,
            mood_decision_gap=gap,
        )
    session_id, _label = _resolve_session(repo, session_ref)
    latest = repo.latest_bucket_scalars(session_id)
    return _efficiency_from_scalars(latest)


@router.delete("/sessions/{session_ref}", status_code=204, response_model=None)
def delete_temperature_session(
    session_ref: str,
    _user: Annotated[str, Depends(require_leadership_user)],
    pulse_repo: Annotated[PulseTemperatureRepository, Depends(get_pulse_repository)],
    message_repo: Annotated[MessageRepository, Depends(get_message_repository)],
) -> Response:
    _ensure_enabled()
    if is_aggregate_session_ref(session_ref):
        raise HTTPException(status_code=400, detail="cannot delete organization pulse view")
    session_id = pulse_repo.resolve_session_id(session_ref)
    if session_id is None:
        raise HTTPException(status_code=404, detail="session not found")
    try:
        deleted = message_repo.delete_session(session_id)
    except Exception:
        logger.warning("temperature session delete failed", exc_info=True)
        raise HTTPException(status_code=502, detail="failed to delete session") from None
    if not deleted:
        raise HTTPException(status_code=404, detail="session not found")
    return Response(status_code=204)
