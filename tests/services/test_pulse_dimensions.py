"""Pulse dimension catalog tests."""

from __future__ import annotations

from services.pulse_dimensions import (
    GAUGE_DIMENSIONS,
    company_posture,
    dimension_catalog,
)


def test_dimension_catalog_includes_fear_and_planned_metrics():
    keys = {row["key"] for row in dimension_catalog()}
    assert "fear" in keys
    assert "dismiss_under_tension" in keys
    assert "confirm_under_pressure" in keys


def test_gauge_dimensions_have_unique_keys():
    keys = [item.key for item in GAUGE_DIMENSIONS]
    assert len(keys) == len(set(keys))


def test_company_posture_labels():
    assert company_posture(temperature=None, tension=None, frustration=None, confidence=None) == "gathering"
    assert company_posture(temperature=0.7, tension=0.2, frustration=0.2, confidence=0.5) == "strained"
    assert company_posture(temperature=0.3, tension=0.2, frustration=0.2, confidence=0.7) == "steady"
