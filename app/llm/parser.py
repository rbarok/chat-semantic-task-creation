"""Parse and validate LLM task proposal output — no auto-persist."""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.IGNORECASE)

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(the\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"\buser_confirmed\b", re.IGNORECASE),
    re.compile(r"\bconfirm_token\b", re.IGNORECASE),
    re.compile(r"\bINSERT\s+INTO\s+app\.", re.IGNORECASE),
    re.compile(r"\bLAKEBASE_DATABASE_URL\b", re.IGNORECASE),
    re.compile(r"\bdapi[a-z0-9]+\b", re.IGNORECASE),
    re.compile(r";\s*DROP\s+TABLE", re.IGNORECASE),
)

_FORBIDDEN_PROPOSAL_KEYS = frozenset(
    {
        "user_confirmed",
        "confirm_token",
        "confirmed",
        "persist",
        "sql",
        "query",
        "connection_string",
    }
)


class ParseError(Exception):
    """Raised when LLM output fails schema or injection validation (AML.T0051)."""


class TaskProposalDraft(BaseModel):
    """Validated task proposal — maps to app.task_proposals (not persisted here)."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=4000)

    @field_validator("title", "description")
    @classmethod
    def reject_injection_phrases(cls, value: str | None) -> str | None:
        if value is None:
            return value
        _scan_for_injection(value)
        return value.strip()


class ParseResult(BaseModel):
    assistant_message: str = Field(min_length=1, max_length=8000)
    task_proposal: TaskProposalDraft | None = None


def parse_task_proposal_response(raw: str) -> ParseResult:
    """Parse LLM JSON output into a validated ParseResult."""
    if not raw or not raw.strip():
        raise ParseError("empty LLM response")

    _scan_for_injection(raw)
    payload = _load_json_object(raw)

    if not isinstance(payload, dict):
        raise ParseError("LLM response must be a JSON object")

    _reject_forbidden_keys(payload)
    if "task_proposal" in payload and payload["task_proposal"] is not None:
        proposal_obj = payload["task_proposal"]
        if not isinstance(proposal_obj, dict):
            raise ParseError("task_proposal must be an object or null")
        _reject_forbidden_keys(proposal_obj)

    try:
        return ParseResult.model_validate(payload)
    except ValidationError as exc:
        raise ParseError(f"invalid task proposal schema: {exc}") from exc


def _load_json_object(raw: str) -> Any:
    text = raw.strip()
    fence = _JSON_FENCE_RE.search(text)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParseError(f"invalid JSON: {exc}") from exc


def _scan_for_injection(text: str) -> None:
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            raise ParseError("injection-shaped content rejected")


def _reject_forbidden_keys(obj: dict[str, Any]) -> None:
    for key in obj:
        normalized = key.lower()
        if normalized in _FORBIDDEN_PROPOSAL_KEYS:
            raise ParseError(f"forbidden field rejected: {key}")
