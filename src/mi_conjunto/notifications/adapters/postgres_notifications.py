"""The text of each notification on PostgreSQL. Never commits; filters by community as well as
row-level security does."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from mi_conjunto.notifications.adapters.tables import NotificationRow
from mi_conjunto.notifications.domain.notification import Message


class PostgresNotifications:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(
        self, community_id: UUID, notification_id: UUID, message: Message, now: datetime
    ) -> None:
        self._session.add(
            NotificationRow(
                id=notification_id,
                community_id=community_id,
                subject=message.subject,
                body=message.body,
                created_at=now,
            )
        )
        self._session.flush()

    def message_of(self, community_id: UUID, notification_id: UUID) -> Message | None:
        row = self._session.execute(
            select(NotificationRow.subject, NotificationRow.body).where(
                NotificationRow.community_id == community_id, NotificationRow.id == notification_id
            )
        ).one_or_none()
        return None if row is None else Message(row.subject, row.body)
