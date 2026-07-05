"""Shared FastAPI dependency factories."""

from __future__ import annotations

from llm.client import LLMClient
from llm.config import LLMConfig
from repositories.conversation_analysis import ConversationAnalysisRepository
from repositories.lakebase_browser import LakebaseBrowserRepository
from repositories.messages import MessageRepository
from repositories.pulse_temperature import PulseTemperatureRepository
from repositories.review_turns import ReviewTurnsRepository
from repositories.task_proposals import TaskProposalRepository
from repositories.tasks import TaskRepository
from repositories.turn_eval_queue import TurnEvalQueueRepository
from repositories.turn_routing import TurnRoutingRepository


def get_message_repository() -> MessageRepository:
    return MessageRepository()


def get_task_proposal_repository() -> TaskProposalRepository:
    return TaskProposalRepository()


def get_task_repository() -> TaskRepository:
    return TaskRepository()


def get_turn_eval_queue_repository() -> TurnEvalQueueRepository:
    return TurnEvalQueueRepository()


def get_llm_client() -> LLMClient:
    return LLMClient(LLMConfig.from_env())


def get_conversation_analysis_repository() -> ConversationAnalysisRepository:
    return ConversationAnalysisRepository()


def get_review_turns_repository() -> ReviewTurnsRepository:
    return ReviewTurnsRepository()


def get_turn_routing_repository() -> TurnRoutingRepository:
    return TurnRoutingRepository()


def get_pulse_repository() -> PulseTemperatureRepository:
    return PulseTemperatureRepository()


def get_lakebase_browser_repository() -> LakebaseBrowserRepository:
    return LakebaseBrowserRepository()
