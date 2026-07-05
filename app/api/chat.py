"""Chat API — capture LLM, message persistence, async eval enqueue (Phase 3 sync lane)."""

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.deps import get_llm_client, get_message_repository, get_turn_eval_queue_repository
from llm.client import LLMClient, extract_assistant_text
from llm.parser import ParseError, parse_task_proposal_response
from llm.prompts import build_chat_messages
from repositories.lakebase_connect import LakebaseConfigError
from repositories.messages import MessageRepository
from repositories.turn_eval_queue import TurnEvalQueueRepository
from services.session_ref import session_ref as make_session_ref

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["chat"])


class ChatRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=256)
    message: str = Field(min_length=1, max_length=8000)
    session_id: UUID | None = None


class TaskProposalOut(BaseModel):
    title: str
    description: str | None = None


class ChatResponse(BaseModel):
    session_id: UUID
    session_ref: str
    assistant_message: str
    task_proposal: TaskProposalOut | None = None


class ChatMessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    created_at: datetime


class ChatSessionOut(BaseModel):
    session_id: UUID
    session_ref: str
    messages: list[ChatMessageOut]


def _refresh_temperature_after_chat(session_id: UUID) -> None:
    try:
        from services.pulse_refresh import refresh_session_temperature

        refresh_session_temperature(session_id)
    except Exception:
        logger.debug("post-chat temperature refresh skipped", exc_info=True)


@router.post("/chat", response_model=ChatResponse)
def post_chat(
    body: ChatRequest,
    background_tasks: BackgroundTasks,
    repo: Annotated[MessageRepository, Depends(get_message_repository)],
    queue_repo: Annotated[TurnEvalQueueRepository, Depends(get_turn_eval_queue_repository)],
    llm: Annotated[LLMClient, Depends(get_llm_client)],
) -> ChatResponse:
    try:
        session_id = body.session_id or repo.create_session(body.user_id)
        if body.session_id is not None:
            owner = repo.get_session_user_id(session_id)
            if owner is None:
                raise HTTPException(status_code=404, detail="session not found")
            if owner != body.user_id:
                raise HTTPException(status_code=403, detail="session access denied")

        history: list[dict[str, str]] = []
        if body.session_id is not None:
            history = [
                {"role": row.role, "content": row.content}
                for row in repo.list_messages(session_id)
                if row.role in {"user", "assistant"}
            ]

        turn_index = sum(1 for item in history if item.get("role") == "user") + 1
        messages = build_chat_messages(body.message, history=history)
        try:
            capture_start = time.perf_counter()
            completion = llm.chat_completion(messages)
            capture_latency_ms = (time.perf_counter() - capture_start) * 1000.0
            raw = extract_assistant_text(completion)
            parsed = parse_task_proposal_response(raw)
        except ParseError as exc:
            raise HTTPException(status_code=502, detail="invalid LLM response") from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail="LLM request failed") from exc

        usage = completion.get("usage") or {}
        user_message_id = repo.insert_message(session_id, "user", body.message)
        assistant_message_id = repo.insert_message(
            session_id, "assistant", parsed.assistant_message
        )
        repo.touch_session(session_id)

        has_proposal = parsed.task_proposal is not None
        queue_repo.enqueue_turn(
            session_id=session_id,
            user_message_id=user_message_id,
            assistant_message_id=assistant_message_id,
            turn_index=turn_index,
            capture_proposed_task=has_proposal,
            capture_task_title=parsed.task_proposal.title if has_proposal else None,
            capture_task_description=(
                parsed.task_proposal.description if has_proposal else None
            ),
            capture_endpoint=llm.config.endpoint_name,
            capture_latency_ms=capture_latency_ms,
            capture_prompt_tokens=usage.get("prompt_tokens"),
            capture_completion_tokens=usage.get("completion_tokens"),
        )
        logger.info(
            "chat turn enqueued session_ref=%s turn_index=%d pending_judge=1",
            make_session_ref(session_id),
            turn_index,
        )
        background_tasks.add_task(_refresh_temperature_after_chat, session_id)
    except (LakebaseConfigError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Lakebase is not configured") from exc
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc

    proposal_out = None
    if parsed.task_proposal is not None:
        proposal_out = TaskProposalOut(
            title=parsed.task_proposal.title,
            description=parsed.task_proposal.description,
        )

    return ChatResponse(
        session_id=session_id,
        session_ref=make_session_ref(session_id),
        assistant_message=parsed.assistant_message,
        task_proposal=proposal_out,
    )


@router.get("/chat/sessions/{session_id}", response_model=ChatSessionOut)
def get_chat_session(
    session_id: UUID,
    user_id: Annotated[str, Query(min_length=1, max_length=256)],
    repo: Annotated[MessageRepository, Depends(get_message_repository)],
) -> ChatSessionOut:
    try:
        owner = repo.get_session_user_id(session_id)
        if owner is None:
            raise HTTPException(status_code=404, detail="session not found")
        if owner != user_id:
            raise HTTPException(status_code=403, detail="session access denied")
        rows = repo.list_messages(session_id)
    except (LakebaseConfigError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Lakebase is not configured") from exc
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc

    return ChatSessionOut(
        session_id=session_id,
        session_ref=make_session_ref(session_id),
        messages=[
            ChatMessageOut(
                id=row.id,
                role=row.role,
                content=row.content,
                created_at=row.created_at,
            )
            for row in rows
            if row.role in {"user", "assistant"}
        ],
    )
