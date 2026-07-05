"""Leadership read API — paginated conversation analysis (SELECT only)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from api.deps import get_conversation_analysis_repository
from api.leadership_auth import require_leadership_user
from repositories.conversation_analysis import (
    ConversationAnalysisRepository,
    ConversationAnalysisRow,
)
from repositories.lakebase_connect import LakebaseConfigError
from services.api_redaction import LEADERSHIP_PREVIEW_MAX, truncate_preview
from services.session_ref import opaque_ref

router = APIRouter(prefix="/api", tags=["conversation-analysis"])

DEFAULT_PAGE_LIMIT = 50
MAX_PAGE_LIMIT = 100


class ConversationAnalysisOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analysis_ref: str = Field(description="Opaque analysis row reference")
    session_ref: str = Field(description="Opaque session reference")
    user_preview: str | None
    assistant_preview: str | None
    is_assignable_task: bool
    confidence: float
    sentiment_polarity: str
    themes: list[str]
    rationale: str | None
    suggested_title: str | None
    created_at: datetime


class ConversationAnalysisListResponse(BaseModel):
    items: list[ConversationAnalysisOut]
    total: int
    limit: int
    offset: int


def _to_out(row: ConversationAnalysisRow) -> ConversationAnalysisOut:
    return ConversationAnalysisOut(
        analysis_ref=opaque_ref(row.id),
        session_ref=opaque_ref(row.session_id),
        user_preview=truncate_preview(row.user_content, limit=LEADERSHIP_PREVIEW_MAX),
        assistant_preview=truncate_preview(row.assistant_content, limit=LEADERSHIP_PREVIEW_MAX),
        is_assignable_task=row.is_assignable_task,
        confidence=row.confidence,
        sentiment_polarity=row.sentiment_polarity,
        themes=row.themes,
        rationale=truncate_preview(row.rationale, limit=LEADERSHIP_PREVIEW_MAX),
        suggested_title=row.suggested_title,
        created_at=row.created_at,
    )


@router.get("/conversation-analysis", response_model=ConversationAnalysisListResponse)
def list_conversation_analysis(
    _leadership_user: Annotated[str, Depends(require_leadership_user)],
    repo: Annotated[ConversationAnalysisRepository, Depends(get_conversation_analysis_repository)],
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConversationAnalysisListResponse:
    try:
        rows, total = repo.list_flagged_turns(limit=limit, offset=offset)
    except (LakebaseConfigError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Lakebase is not configured") from exc
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc

    return ConversationAnalysisListResponse(
        items=[_to_out(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )
