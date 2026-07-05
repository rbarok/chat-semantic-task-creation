"""Shared turn helpers for judge + MLflow sidecar workers."""

from __future__ import annotations

from uuid import UUID

from bundle_paths import message_by_id

__all__ = ["message_by_id", "history_before_turn"]


def history_before_turn(
    messages: list,
    *,
    user_message_id: UUID,
) -> list[dict[str, str]]:
    history: list[dict[str, str]] = []
    for row in messages:
        if row.id == user_message_id:
            break
        if row.role in {"user", "assistant"}:
            history.append({"role": row.role, "content": row.content})
    return history
