"""Shared in-memory repository fakes for API and integration tests."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

import psycopg.errors

from repositories.messages import ChatMessageRow, MessageRepository
from repositories.task_proposals import TaskProposalRepository, TaskProposalRow
from repositories.tasks import TaskRepository, TaskRow


class FakeMessageRepository(MessageRepository):
    def __init__(self) -> None:
        self.sessions: dict[UUID, dict] = {}
        self.messages: list[ChatMessageRow] = []
        self.owner_by_session: dict[UUID, str] = {}

    def create_session(self, user_id: str, title: str | None = None) -> UUID:
        session_id = uuid4()
        self.sessions[session_id] = {"user_id": user_id, "title": title}
        return session_id

    def touch_session(self, session_id: UUID) -> None:
        if session_id not in self.sessions:
            raise KeyError(session_id)

    def insert_message(self, session_id: UUID, role: str, content: str) -> UUID:
        message_id = uuid4()
        self.messages.append(
            ChatMessageRow(
                id=message_id,
                session_id=session_id,
                role=role,
                content=content,
                created_at=datetime.now(timezone.utc),
            )
        )
        return message_id

    def list_messages(self, session_id: UUID, *, limit: int = 100) -> list[ChatMessageRow]:
        return [m for m in self.messages if m.session_id == session_id][:limit]

    def get_session_user_id(self, session_id: UUID) -> str | None:
        if session_id in self.owner_by_session:
            return self.owner_by_session[session_id]
        session = self.sessions.get(session_id)
        if session is None:
            return None
        return session.get("user_id")

    def resolve_session_id(self, session_ref: str) -> UUID | None:
        return None

    def delete_session(self, session_id: UUID) -> bool:
        if session_id not in self.sessions and session_id not in self.owner_by_session:
            return False
        self.sessions.pop(session_id, None)
        self.owner_by_session.pop(session_id, None)
        self.messages = [m for m in self.messages if m.session_id != session_id]
        return True


class FakeTurnEvalQueueRepository:
    def __init__(self) -> None:
        self.enqueues: list[dict] = []

    def enqueue_turn(self, **kwargs) -> None:
        self.enqueues.append(kwargs)


class FakeTaskProposalRepository(TaskProposalRepository):
    def __init__(self) -> None:
        self.proposals: dict[UUID, TaskProposalRow] = {}
        self.session_owners: dict[UUID, str] = {}
        self.tasks_created = 0

    def seed_pending(self, proposal_id: UUID | None = None, *, user_id: str = "user-1") -> TaskProposalRow:
        proposal_id = proposal_id or uuid4()
        session_id = uuid4()
        now = datetime.now(timezone.utc)
        row = TaskProposalRow(
            id=proposal_id,
            session_id=session_id,
            message_id=None,
            title="Call customer",
            description="Follow up on pricing",
            payload=None,
            status="pending",
            created_at=now,
            updated_at=now,
        )
        self.proposals[proposal_id] = row
        self.session_owners[session_id] = user_id
        return row

    def create_proposal(self, *, session_id, title, description=None, message_id=None, payload=None):
        proposal_id = uuid4()
        now = datetime.now(timezone.utc)
        row = TaskProposalRow(
            id=proposal_id,
            session_id=session_id,
            message_id=message_id,
            title=title,
            description=description,
            payload=payload,
            status="pending",
            created_at=now,
            updated_at=now,
        )
        self.proposals[proposal_id] = row
        return row

    def get_proposal(self, proposal_id: UUID) -> TaskProposalRow | None:
        return self.proposals.get(proposal_id)

    def list_by_session(self, session_id: UUID) -> list[TaskProposalRow]:
        return [p for p in self.proposals.values() if p.session_id == session_id]

    def update_status(self, proposal_id: UUID, status: str) -> TaskProposalRow | None:
        row = self.proposals.get(proposal_id)
        if row is None:
            return None
        updated = TaskProposalRow(
            id=row.id,
            session_id=row.session_id,
            message_id=row.message_id,
            title=row.title,
            description=row.description,
            payload=row.payload,
            status=status,
            created_at=row.created_at,
            updated_at=datetime.now(timezone.utc),
        )
        self.proposals[proposal_id] = updated
        return updated


class FakeTaskRepository(TaskRepository):
    def __init__(self) -> None:
        self.tasks: dict[UUID, TaskRow] = {}
        self.by_proposal: dict[UUID, UUID] = {}

    def create_task(self, *, user_id, title, description, proposal_id=None) -> TaskRow:
        if proposal_id is not None and proposal_id in self.by_proposal:
            raise psycopg.errors.UniqueViolation("duplicate")
        task_id = uuid4()
        now = datetime.now(timezone.utc)
        row = TaskRow(
            id=task_id,
            proposal_id=proposal_id,
            user_id=user_id,
            title=title,
            description=description,
            status="open",
            confirmed_at=now,
            created_at=now,
            updated_at=now,
        )
        self.tasks[task_id] = row
        if proposal_id is not None:
            self.by_proposal[proposal_id] = task_id
        return row

    def get_task(self, task_id: UUID) -> TaskRow | None:
        return self.tasks.get(task_id)
