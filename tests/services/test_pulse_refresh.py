"""Pulse refresh service tests."""

from __future__ import annotations

from uuid import UUID

from services.pulse_refresh import refresh_stale_sessions


def test_refresh_stale_sessions_integrates(monkeypatch):
    seen: list[UUID] = []

    class FakeRepo:
        def sessions_needing_refresh(self, *, limit: int = 25):
            return [UUID("550e8400-e29b-41d4-a716-446655440000")]

    def fake_run(session_id, repo=None):
        seen.append(session_id)
        return True

    monkeypatch.setattr("services.pulse_refresh.PulseTemperatureRepository", FakeRepo)
    monkeypatch.setattr("services.pulse_refresh.run_session_integrator", fake_run)
    monkeypatch.setenv("PULSE_AUTO_REFRESH", "1")

    assert refresh_stale_sessions(limit=5) == 1
    assert len(seen) == 1


def test_refresh_disabled(monkeypatch):
    monkeypatch.setenv("PULSE_AUTO_REFRESH", "0")
    assert refresh_stale_sessions() == 0
