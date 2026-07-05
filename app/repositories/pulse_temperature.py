"""Lakebase access for pulse temperature tables."""

from __future__ import annotations

from repositories.lakebase_connect import ConnectionFactory, default_connection_factory
from repositories.pulse_temperature_models import (
    CompanySentimentSummary,
    PulseEventRow,
    SemanticCurrentRow,
    SessionPulseSummary,
    TimeseriesRow,
    _parse_concept_tags,
    _row_to_timeseries,
)
from repositories.pulse_temperature_reads import PulseTemperatureReads
from repositories.pulse_temperature_writes import PulseTemperatureWrites

__all__ = [
    "CompanySentimentSummary",
    "PulseEventRow",
    "PulseTemperatureRepository",
    "SemanticCurrentRow",
    "SessionPulseSummary",
    "TimeseriesRow",
    "_parse_concept_tags",
    "_row_to_timeseries",
]


class PulseTemperatureRepository(PulseTemperatureReads, PulseTemperatureWrites):
    def __init__(self, connect: ConnectionFactory | None = None) -> None:
        self._connect = connect or default_connection_factory()
