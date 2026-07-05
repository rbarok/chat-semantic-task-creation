"""Shared LLM client fakes for API and integration tests."""

from __future__ import annotations

import json
from types import SimpleNamespace

from llm.client import LLMClient, RateLimiter
from llm.config import LLMConfig


class _FakeServing:
    def __init__(self, response_text: str) -> None:
        self.response_text = response_text
        self.last_messages = None

    def query(self, **kwargs):
        self.last_messages = kwargs.get("messages")
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(role="assistant", content=self.response_text),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2),
        )


class FakeLLMClient(LLMClient):
    def __init__(self, response_text: str, *, endpoint_name: str = "test-endpoint") -> None:
        super().__init__(
            LLMConfig(endpoint_name=endpoint_name),
            serving_client=_FakeServing(response_text),
            rate_limiter=RateLimiter(100),
        )


def llm_json(*, assistant: str, title: str, description: str | None = None) -> str:
    payload: dict[str, object] = {
        "assistant_message": assistant,
        "task_proposal": {"title": title},
    }
    if description is not None:
        payload["task_proposal"] = {"title": title, "description": description}
    return json.dumps(payload)
