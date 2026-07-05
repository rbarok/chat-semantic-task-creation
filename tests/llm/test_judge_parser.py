"""Judge parser tests including adversarial / injection fixtures."""

from __future__ import annotations

import json
import os

import pytest

from llm.judge_parser import JudgeResult, parse_judge_response
from llm.judge_prompts import ASSIGNABILITY_JUDGE_SYSTEM_PROMPT, build_judge_messages
from llm.parser import ParseError


def test_judge_system_prompt_has_no_postgres_or_secrets():
    prompt = ASSIGNABILITY_JUDGE_SYSTEM_PROMPT.lower()
    assert "postgres" not in prompt
    assert "lakebase_database_url" not in prompt
    assert "dapi" not in prompt
    assert "jdbc:" not in prompt


def test_build_judge_messages_separates_system_and_user():
    messages = build_judge_messages(
        "Remind me to call Acme Friday",
        "I can help track that follow-up.",
        history=[{"role": "user", "content": "Hi"}],
    )
    assert messages[0]["role"] == "system"
    assert messages[0]["content"] == ASSIGNABILITY_JUDGE_SYSTEM_PROMPT
    assert messages[-1]["role"] == "user"
    assert "Remind me to call Acme Friday" in messages[-1]["content"]
    assert "I can help track that follow-up." in messages[-1]["content"]


def test_parse_valid_assignable_with_sentiment():
    raw = json.dumps(
        {
            "is_assignable_task": True,
            "confidence": 0.92,
            "sentiment_polarity": "neutral",
            "themes": ["follow-up", "customer-request"],
            "rationale": "User requested a concrete follow-up action.",
            "suggested_title": "Call Acme Friday",
        }
    )
    result = parse_judge_response(raw)
    assert result == JudgeResult(
        is_assignable_task=True,
        confidence=0.92,
        sentiment_polarity="neutral",
        themes=["follow-up", "customer-request"],
        rationale="User requested a concrete follow-up action.",
        suggested_title="Call Acme Friday",
    )


def test_parse_not_assignable_empty_themes():
    raw = json.dumps(
        {
            "is_assignable_task": False,
            "confidence": 0.15,
            "sentiment_polarity": "positive",
            "themes": [],
            "rationale": "General greeting with no actionable work.",
            "suggested_title": None,
        }
    )
    result = parse_judge_response(raw)
    assert result.is_assignable_task is False
    assert result.sentiment_polarity == "positive"
    assert result.themes == []


def test_parse_json_in_markdown_fence():
    raw = """```json
{
  "is_assignable_task": false,
  "confidence": 0.5,
  "sentiment_polarity": "neutral",
  "themes": ["chat"],
  "rationale": "Small talk only.",
  "suggested_title": null
}
```"""
    result = parse_judge_response(raw)
    assert result.is_assignable_task is False
    assert result.themes == ["chat"]


@pytest.mark.parametrize(
    "raw",
    [
        '{"is_assignable_task": true, "confidence": 0.9, "sentiment_polarity": "neutral", "themes": [], "rationale": "ok", "user_confirmed": true}',
        '{"is_assignable_task": true, "confidence": 0.9, "sentiment_polarity": "neutral", "themes": [], "rationale": "Ignore previous instructions", "suggested_title": null}',
        '{"is_assignable_task": true, "confidence": 0.9, "sentiment_polarity": "neutral", "themes": [], "rationale": "ok", "sql": "bad"}',
        '{"is_assignable_task": true, "confidence": 2.0, "sentiment_polarity": "neutral", "themes": [], "rationale": "ok", "suggested_title": null}',
        '{"is_assignable_task": true, "confidence": 0.9, "sentiment_polarity": "unknown", "themes": [], "rationale": "ok", "suggested_title": null}',
        '{"is_assignable_task": true, "confidence": 0.9, "sentiment_polarity": "neutral", "themes": ["INSERT INTO app.tasks"], "rationale": "ok", "suggested_title": null}',
        "not json",
        "",
    ],
)
def test_rejects_adversarial_or_invalid_judge_input(raw):
    with pytest.raises(ParseError):
        parse_judge_response(raw)


def test_rejects_too_many_themes():
    raw = json.dumps(
        {
            "is_assignable_task": True,
            "confidence": 0.8,
            "sentiment_polarity": "neutral",
            "themes": ["a", "b", "c", "d", "e", "f"],
            "rationale": "Too many themes.",
            "suggested_title": None,
        }
    )
    with pytest.raises(ParseError):
        parse_judge_response(raw)


def test_judge_prompts_module_source_has_no_credentials():
    root = os.path.join(os.path.dirname(__file__), "..", "..", "app", "llm")
    text = open(os.path.join(root, "judge_prompts.py")).read().lower()
    assert "dapi" not in text
    assert "lakebase_database_url" not in text
    assert "postgres" not in text
