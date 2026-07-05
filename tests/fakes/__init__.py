"""Shared test doubles."""

from tests.fakes.llm import FakeLLMClient, llm_json
from tests.fakes.repositories import (
    FakeMessageRepository,
    FakeTaskProposalRepository,
    FakeTaskRepository,
    FakeTurnEvalQueueRepository,
)

__all__ = [
    "FakeLLMClient",
    "FakeMessageRepository",
    "FakeTaskProposalRepository",
    "FakeTaskRepository",
    "FakeTurnEvalQueueRepository",
    "llm_json",
]
