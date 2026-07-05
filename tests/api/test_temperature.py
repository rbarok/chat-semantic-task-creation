"""Temperature API tests."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from main import app
from api.deps import get_pulse_repository
from api.deps import get_message_repository
from repositories.pulse_temperature import (
    PulseEventRow,
    SemanticCurrentRow,
    SessionPulseSummary,
    TimeseriesRow,
)
from services.session_ref import AGGREGATE_SESSION_REF, session_ref

client = TestClient(app)
LEADERSHIP_HEADERS = {"X-Leadership-User-Id": "dev-user"}

SESSION_ID = UUID("550e8400-e29b-41d4-a716-446655440000")
SESSION_REF = session_ref(SESSION_ID)
NOW = datetime(2026, 7, 2, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def temperature_env(monkeypatch):
    monkeypatch.setenv("TEMPERATURE_TAB_ENABLED", "1")
    monkeypatch.setenv("BUNDLE_TARGET", "dev")
    monkeypatch.setenv("LEADERSHIP_USER_IDS", "dev-user")


class FakePulseRepo:
    def list_sessions_with_pulse(self, *, limit: int = 50):
        return [
            SessionPulseSummary(
                session_id=SESSION_ID,
                title="Deploy discussion",
                updated_at=NOW,
                latest_temperature=0.55,
                latest_tension=0.42,
            )
        ]

    def resolve_session_id(self, ref: str):
        return SESSION_ID if ref == SESSION_REF else None

    def get_session_title(self, session_id: UUID):
        return "Deploy discussion"

    def list_timeseries(self, session_id: UUID, *, limit: int = 48):
        return [
            TimeseriesRow(
                bucket_start=NOW,
                bucket_end=NOW,
                velocity_index=0.4,
                tension_index=0.42,
                frustration=0.3,
                fear=0.2,
                confidence=0.65,
                queue_pressure=0.25,
                temperature=0.55,
                decision_latency=90.0,
                override_rate=0.1,
                mood_decision_gap=0.05,
                message_count=8,
                turn_count=4,
            )
        ]

    def latest_bucket_scalars(self, session_id: UUID):
        from services.pulse_integrator import BucketScalars

        return BucketScalars(
            velocity_index=0.4,
            tension_index=0.42,
            frustration=0.3,
            fear=0.2,
            confidence=0.65,
            queue_pressure=0.25,
            temperature=0.55,
            decision_latency=90.0,
            override_rate=0.1,
            mood_decision_gap=0.05,
            message_count=8,
            turn_count=4,
        )

    def list_events(self, session_id: UUID, *, limit: int = 50):
        return [
            PulseEventRow(
                event_at=NOW,
                event_type="tension_spike",
                summary="Semantic tension rose — consider pausing approvals.",
                dimension="tension_index",
                delta=0.2,
                suggestion_kind="slow_down",
            )
        ]

    def list_currents(self, session_id: UUID, *, limit: int = 10):
        return [
            SemanticCurrentRow(
                title="deploy",
                summary="Recurring theme in session.",
                concept_tags=["deploy"],
                status="active",
                turn_count=3,
                linked_task_count=0,
                last_seen_at=NOW,
            )
        ]

    def aggregate_session_summary(self):
        return SessionPulseSummary(
            session_id=SESSION_ID,
            title=None,
            updated_at=NOW,
            latest_temperature=0.48,
            latest_tension=0.38,
        )

    def aggregate_efficiency(self):
        return 75.0, 0.08, 0.12

    def list_aggregate_timeseries(self, *, limit: int = 48):
        return self.list_timeseries(SESSION_ID, limit=limit)

    def list_aggregate_events(self, *, limit: int = 50):
        return self.list_events(SESSION_ID, limit=limit)

    def list_aggregate_currents(self, *, limit: int = 10):
        return self.list_currents(SESSION_ID, limit=limit)

    def company_sentiment_summary(self):
        from repositories.pulse_temperature import CompanySentimentSummary

        return CompanySentimentSummary(
            session_count=2,
            updated_at=NOW,
            temperature=0.48,
            tension_index=0.38,
            frustration=0.25,
            fear=0.15,
            confidence=0.62,
            queue_pressure=0.2,
            velocity_index=0.35,
            active_theme_count=1,
        )


class FakeMessageRepo:
    def __init__(self) -> None:
        self.deleted: list[UUID] = []

    def delete_session(self, session_id: UUID) -> bool:
        self.deleted.append(session_id)
        return True


@pytest.fixture(autouse=True)
def fake_repo(monkeypatch):
    fake = FakePulseRepo()
    fake_messages = FakeMessageRepo()
    app.dependency_overrides[get_pulse_repository] = lambda: fake
    app.dependency_overrides[get_message_repository] = lambda: fake_messages
    monkeypatch.setattr("api.temperature.refresh_stale_sessions", lambda **_: 0)
    monkeypatch.setattr("api.temperature.refresh_session_temperature", lambda _: False)
    yield fake
    app.dependency_overrides.pop(get_pulse_repository, None)
    app.dependency_overrides.pop(get_message_repository, None)


def test_temperature_disabled_returns_403(monkeypatch):
    monkeypatch.setenv("TEMPERATURE_TAB_ENABLED", "0")
    response = client.get("/api/temperature/sessions", headers=LEADERSHIP_HEADERS)
    assert response.status_code == 403


def test_temperature_requires_leadership():
    response = client.get("/api/temperature/sessions")
    assert response.status_code == 401


def test_temperature_sessions_redacted():
    response = client.get("/api/temperature/sessions", headers=LEADERSHIP_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 2
    assert body[0]["session_ref"] == AGGREGATE_SESSION_REF
    assert body[1]["session_ref"] == SESSION_REF
    assert body[1]["session_label"] == "Deploy discussion"
    text = str(body).lower()
    assert str(SESSION_ID).lower() not in text
    assert "token" not in text
    assert "databricks" not in text


def test_temperature_aggregate_series():
    response = client.get(
        f"/api/temperature/sessions/{AGGREGATE_SESSION_REF}/series",
        headers=LEADERSHIP_HEADERS,
    )
    assert response.status_code == 200
    series = response.json()
    assert series["session_ref"] == AGGREGATE_SESSION_REF
    assert series["efficiency"]["decision_latency"] == 75.0


def test_temperature_series_and_events():
    response = client.get(
        f"/api/temperature/sessions/{SESSION_REF}/series",
        headers=LEADERSHIP_HEADERS,
    )
    assert response.status_code == 200
    series = response.json()
    assert series["session_ref"] == SESSION_REF
    assert len(series["points"]) == 1
    assert series["efficiency"]["override_rate"] == 0.1

    events = client.get(
        f"/api/temperature/sessions/{SESSION_REF}/events",
        headers=LEADERSHIP_HEADERS,
    )
    assert events.status_code == 200
    assert events.json()[0]["event_type"] == "tension_spike"


def test_temperature_aggregate_currents():
    response = client.get(
        f"/api/temperature/sessions/{AGGREGATE_SESSION_REF}/currents",
        headers=LEADERSHIP_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()[0]["title"] == "deploy"


def test_delete_temperature_session():
    response = client.delete(
        f"/api/temperature/sessions/{SESSION_REF}",
        headers=LEADERSHIP_HEADERS,
    )
    assert response.status_code == 204


def test_delete_aggregate_session_rejected():
    response = client.delete(
        f"/api/temperature/sessions/{AGGREGATE_SESSION_REF}",
        headers=LEADERSHIP_HEADERS,
    )
    assert response.status_code == 400


def test_temperature_dimensions_catalog():
    response = client.get("/api/temperature/dimensions", headers=LEADERSHIP_HEADERS)
    assert response.status_code == 200
    body = response.json()
    keys = {row["key"] for row in body["dimensions"]}
    assert "fear" in keys
    assert "dismiss_under_tension" in keys
    assert body["categories"]["mood"] == "Mood & risk"


def test_company_sentiment_summary():
    response = client.get("/api/temperature/sentiment", headers=LEADERSHIP_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["session_count"] == 2
    assert body["posture"] in {"steady", "elevated", "strained", "mixed", "gathering"}
    assert "averages" in body
