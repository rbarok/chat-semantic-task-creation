"""Opaque session references for leadership APIs — no raw UUIDs in responses."""

from __future__ import annotations

import hashlib
from uuid import UUID

# Virtual leadership view — rolls up latest pulse across all chat sessions.
AGGREGATE_SESSION_REF = "org-latest"
AGGREGATE_SESSION_LABEL = "Organization pulse (latest)"
RECENT_SESSION_SCAN_LIMIT = 200


def is_aggregate_session_ref(ref: str) -> bool:
    return ref == AGGREGATE_SESSION_REF


def session_ref(session_id: UUID) -> str:
    digest = hashlib.sha256(str(session_id).encode("utf-8")).hexdigest()
    return digest[:12]


def opaque_ref(value: UUID) -> str:
    """12-char opaque reference for any UUID (session, routing, proposal, etc.)."""
    return session_ref(value)


def matches_session_ref(session_id: UUID, ref: str) -> bool:
    if not ref or len(ref) != 12:
        return False
    return session_ref(session_id) == ref.lower()


def matches_opaque_ref(value: UUID, ref: str) -> bool:
    return matches_session_ref(value, ref)


def resolve_id_from_ref(ref: str, candidates: list[UUID]) -> UUID | None:
    """Match opaque ref against a list of UUID candidates (newest-first scan)."""
    for candidate in candidates:
        if matches_opaque_ref(candidate, ref):
            return candidate
    return None
