"""Aggregate semantic currents query tests."""

from __future__ import annotations

from repositories.pulse_temperature import _parse_concept_tags


def test_parse_concept_tags_list():
    assert _parse_concept_tags(["deploy", "risk"]) == ["deploy", "risk"]


def test_parse_concept_tags_json_string():
    assert _parse_concept_tags('["deploy"]') == ["deploy"]


def test_parse_concept_tags_invalid():
    assert _parse_concept_tags(None) == []
    assert _parse_concept_tags({}) == []
