"""Tests for LLM client and rate limiting (mock by default)."""

from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from llm.client import LLMClient, RateLimitError, RateLimiter
from llm.config import LLMConfig


@pytest.fixture
def llm_config() -> LLMConfig:
    return LLMConfig(
        endpoint_name="test-endpoint",
        profile="DEFAULT",
        requests_per_minute=2,
        max_tokens=256,
        temperature=0.1,
    )


@pytest.fixture
def mock_serving():
    mock = MagicMock()
    mock.query.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(role="assistant", content="Hello from mock"),
                finish_reason="stop",
            )
        ],
        usage=SimpleNamespace(prompt_tokens=5, completion_tokens=3, total_tokens=8),
    )
    return mock


def test_config_from_env_requires_endpoint(monkeypatch):
    monkeypatch.delenv("LLM_SERVING_ENDPOINT_NAME", raising=False)
    with pytest.raises(ValueError, match="LLM_SERVING_ENDPOINT_NAME"):
        LLMConfig.from_env()


def test_config_from_env_reads_values(monkeypatch):
    monkeypatch.setenv("LLM_SERVING_ENDPOINT_NAME", "my-model")
    monkeypatch.setenv("LLM_RATE_LIMIT_RPM", "10")
    cfg = LLMConfig.from_env()
    assert cfg.endpoint_name == "my-model"
    assert cfg.requests_per_minute == 10


def test_rate_limiter_blocks_excess_requests():
    limiter = RateLimiter(max_requests=2, period_seconds=60.0)
    limiter.acquire()
    limiter.acquire()
    with pytest.raises(RateLimitError):
        limiter.acquire()


def test_client_chat_returns_assistant_content(llm_config, mock_serving):
    client = LLMClient(llm_config, serving_client=mock_serving, rate_limiter=RateLimiter(10))
    text = client.chat([{"role": "user", "content": "Hi"}])
    assert text == "Hello from mock"
    mock_serving.query.assert_called_once()
    call_kwargs = mock_serving.query.call_args.kwargs
    assert call_kwargs["name"] == "test-endpoint"
    assert call_kwargs["max_tokens"] == 256


def test_client_chat_normalizes_block_content(llm_config):
    mock = MagicMock()
    mock.query.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    role="assistant",
                    content=[{"type": "text", "text": '{"assistant_message":"Hi","task_proposal":null}'}],
                ),
                finish_reason="stop",
            )
        ],
        usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2),
    )
    client = LLMClient(llm_config, serving_client=mock, rate_limiter=RateLimiter(10))
    text = client.chat([{"role": "user", "content": "Hi"}])
    assert "assistant_message" in text


def test_client_enforces_rate_limit(llm_config, mock_serving):
    limiter = RateLimiter(max_requests=1, period_seconds=60.0)
    client = LLMClient(llm_config, serving_client=mock_serving, rate_limiter=limiter)
    client.chat([{"role": "user", "content": "first"}])
    with pytest.raises(RateLimitError):
        client.chat([{"role": "user", "content": "second"}])


def test_no_credentials_in_llm_module_sources():
    root = os.path.join(os.path.dirname(__file__), "..", "..", "app", "llm")
    for name in ("client.py", "config.py"):
        text = open(os.path.join(root, name)).read().lower()
        assert "dapi" not in text
        assert "password" not in text
        assert "api_key" not in text


@pytest.mark.live
def test_live_smoke_chat():
    if os.environ.get("PREFLIGHT_LIVE") != "1":
        pytest.skip("Set PREFLIGHT_LIVE=1 for live LLM smoke test")
    if not os.environ.get("LLM_SERVING_ENDPOINT_NAME"):
        pytest.skip("LLM_SERVING_ENDPOINT_NAME not set")

    client = LLMClient(LLMConfig.from_env())
    reply = client.chat([{"role": "user", "content": "Reply with exactly: pong"}])
    assert isinstance(reply, str)
    assert len(reply) > 0
