"""Parse and validate judge LLM output — no auto-persist."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from llm.parser import (
    ParseError,
    _load_json_object,
    _reject_forbidden_keys,
    _scan_for_injection,
)

SentimentPolarity = Literal["positive", "neutral", "negative"]

_MAX_THEMES = 5
_MAX_THEME_LEN = 64


class JudgeResult(BaseModel):
    """Shadow judge score for assignability and sentiment on one chat turn."""

    model_config = ConfigDict(extra="forbid")

    is_assignable_task: bool
    confidence: float = Field(ge=0.0, le=1.0)
    sentiment_polarity: SentimentPolarity
    themes: list[str] = Field(default_factory=list, max_length=_MAX_THEMES)
    rationale: str = Field(min_length=1, max_length=2000)
    suggested_title: str | None = Field(default=None, max_length=500)

    @field_validator("themes")
    @classmethod
    def validate_themes(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for theme in value:
            text = theme.strip()
            if not text:
                continue
            if len(text) > _MAX_THEME_LEN:
                raise ValueError(f"theme exceeds {_MAX_THEME_LEN} characters")
            _scan_for_injection(text)
            cleaned.append(text)
        return cleaned

    @field_validator("rationale", "suggested_title")
    @classmethod
    def reject_injection_phrases(cls, value: str | None) -> str | None:
        if value is None:
            return value
        _scan_for_injection(value)
        return value.strip()


def parse_judge_response(raw: str) -> JudgeResult:
    """Parse judge LLM JSON output into a validated JudgeResult."""
    if not raw or not raw.strip():
        raise ParseError("empty judge LLM response")

    _scan_for_injection(raw)
    payload = _load_json_object(raw)

    if not isinstance(payload, dict):
        raise ParseError("judge response must be a JSON object")

    _reject_forbidden_keys(payload)

    try:
        return JudgeResult.model_validate(payload)
    except ValidationError as exc:
        raise ParseError(f"invalid judge schema: {exc}") from exc
