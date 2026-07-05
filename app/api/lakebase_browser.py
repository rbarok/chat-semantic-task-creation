"""Dev-only read-only Lakebase table browser API."""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.deps import get_lakebase_browser_repository
from api.leadership_auth import require_leadership_user
from repositories.lakebase_browser import (
    DEFAULT_LIMIT,
    REDACTION_NOTE,
    LakebaseBrowserRepository,
)
from services.api_redaction import redact_browse_page
from services.dev_features import lakebase_browser_enabled

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/lakebase/browse", tags=["lakebase-browser"])


class TableMetaOut(BaseModel):
    key: str
    label: str
    classification: str
    redaction_note: str = Field(default=REDACTION_NOTE)


class BrowseTableOut(BaseModel):
    table: str
    columns: list[str]
    rows: list[dict[str, Any]]
    total: int
    limit: int
    offset: int
    redaction_note: str = Field(default=REDACTION_NOTE)


def _ensure_browser_enabled() -> None:
    if not lakebase_browser_enabled():
        raise HTTPException(status_code=403, detail="lakebase browser is disabled")


def _redact_browse_page(page) -> BrowseTableOut:
    columns, rows = redact_browse_page(page.columns, page.rows)
    return BrowseTableOut(
        table=page.table,
        columns=columns,
        rows=rows,
        total=page.total,
        limit=page.limit,
        offset=page.offset,
        redaction_note=page.redaction_note,
    )


@router.get("/tables", response_model=list[TableMetaOut])
def list_browse_tables(
    user: Annotated[str, Depends(require_leadership_user)],
    repo: Annotated[LakebaseBrowserRepository, Depends(get_lakebase_browser_repository)],
) -> list[TableMetaOut]:
    _ensure_browser_enabled()
    logger.info("lakebase browse list_tables viewer=%s", user)
    return [
        TableMetaOut(key=t.key, label=t.label, classification=t.classification)
        for t in repo.list_tables()
    ]


@router.get("/{table_key}", response_model=BrowseTableOut)
def browse_table(
    table_key: str,
    user: Annotated[str, Depends(require_leadership_user)],
    repo: Annotated[LakebaseBrowserRepository, Depends(get_lakebase_browser_repository)],
    limit: Annotated[int, Query(ge=1, le=200)] = DEFAULT_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> BrowseTableOut:
    _ensure_browser_enabled()
    try:
        page = repo.browse_table(table_key, limit=limit, offset=offset)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="unknown table") from exc
    except Exception as exc:
        logger.warning(
            "lakebase browse failed viewer=%s table=%s error=%s",
            user,
            table_key,
            type(exc).__name__,
        )
        raise HTTPException(status_code=502, detail="failed to read table") from exc

    logger.info(
        "lakebase browse viewer=%s table=%s offset=%d limit=%d total=%d",
        user,
        table_key,
        offset,
        limit,
        page.total,
    )
    return _redact_browse_page(page)
