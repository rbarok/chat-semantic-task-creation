"""Databricks Foundation Model / serving endpoint client with rate limits."""

from __future__ import annotations

import logging
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import Any, Protocol, Sequence

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.serving import ChatMessage

from llm.config import LLMConfig
from repositories.lakebase_connect import workspace_client_for_runtime

logger = logging.getLogger(__name__)


class RateLimitError(Exception):
    """Raised when the client exceeds configured inference rate limits (AML.T0029)."""


class ServingClient(Protocol):
    def query(self, **kwargs: Any) -> Any: ...


class RateLimiter:
    """Fixed-window request limiter for LLM calls."""

    def __init__(self, max_requests: int, period_seconds: float = 60.0) -> None:
        if max_requests < 1:
            raise ValueError("max_requests must be at least 1")
        self._max_requests = max_requests
        self._period_seconds = period_seconds
        self._timestamps: deque[float] = deque()

    def acquire(self) -> None:
        now = time.monotonic()
        while self._timestamps and now - self._timestamps[0] >= self._period_seconds:
            self._timestamps.popleft()
        if len(self._timestamps) >= self._max_requests:
            raise RateLimitError(
                f"LLM rate limit exceeded: {self._max_requests} requests "
                f"per {self._period_seconds:.0f}s"
            )
        self._timestamps.append(now)


class LLMClient:
    """Workspace-authenticated chat client — metadata logging only (no prompt bodies)."""

    def __init__(
        self,
        config: LLMConfig,
        *,
        workspace_client: WorkspaceClient | None = None,
        rate_limiter: RateLimiter | None = None,
        serving_client: ServingClient | None = None,
    ) -> None:
        self._config = config
        self._workspace = workspace_client or workspace_client_for_runtime()
        self._serving: ServingClient = serving_client or self._workspace.serving_endpoints
        self._rate_limiter = rate_limiter or RateLimiter(
            max_requests=config.requests_per_minute,
            period_seconds=60.0,
        )

    @property
    def config(self) -> LLMConfig:
        return self._config

    def chat(
        self,
        messages: Sequence[dict[str, str]],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> str:
        """Return assistant text from a chat completion."""
        result = self.chat_completion(
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        return extract_assistant_text(result)

    def chat_completion(
        self,
        messages: Sequence[dict[str, str]],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        self._rate_limiter.acquire()
        self._log_request_metadata(messages)

        timeout_s = self._config.timeout_seconds
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(
                    self._serving.query,
                    name=self._config.endpoint_name,
                    messages=[ChatMessage.from_dict(dict(m)) for m in messages],
                    max_tokens=max_tokens if max_tokens is not None else self._config.max_tokens,
                    temperature=(
                        temperature if temperature is not None else self._config.temperature
                    ),
                )
                response = future.result(timeout=timeout_s)
        except FuturesTimeoutError as exc:
            raise RuntimeError(f"LLM request timed out after {timeout_s:.0f}s") from exc
        return _response_to_dict(response)

    def _log_request_metadata(self, messages: Sequence[dict[str, str]]) -> None:
        roles = [m.get("role", "unknown") for m in messages]
        logger.info(
            "llm_request endpoint=%s message_count=%d roles=%s",
            self._config.endpoint_name,
            len(messages),
            roles,
        )


def extract_assistant_text(completion: dict[str, Any]) -> str:
    """Return assistant text from a chat_completion dict."""
    choices = completion.get("choices") or []
    if not choices:
        raise RuntimeError("LLM response missing choices")
    message = choices[0].get("message") or {}
    content = _normalize_assistant_content(message.get("content"))
    if not content:
        raise RuntimeError("LLM response missing assistant content")
    return content


def _normalize_assistant_content(content: Any) -> str:
    """Coerce model output to plain text (some endpoints return content blocks)."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                text = block.get("text") or block.get("content")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return str(content)


def _response_to_dict(response: Any) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if getattr(response, "choices", None):
        result["choices"] = [
            {
                "message": {
                    "role": c.message.role if c.message else None,
                    "content": c.message.content if c.message else None,
                },
                "finish_reason": c.finish_reason,
            }
            for c in response.choices
        ]
    usage = getattr(response, "usage", None)
    if usage is not None:
        result["usage"] = {
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "total_tokens": usage.total_tokens,
        }
    return result
