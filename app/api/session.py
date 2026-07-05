"""Session identity for chat + leadership-gated routes."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from api.leadership_auth import (
    is_leadership_eligible,
    resolve_viewer_user_id,
)

router = APIRouter(prefix="/api", tags=["session"])


class MeResponse(BaseModel):
    user_id: str
    leadership_eligible: bool


@router.get("/me", response_model=MeResponse)
def get_me(request: Request) -> MeResponse:
    """Return verified viewer identity and leadership eligibility (matches server auth gates)."""
    user_id = resolve_viewer_user_id(request)
    return MeResponse(user_id=user_id, leadership_eligible=is_leadership_eligible(request, user_id))
