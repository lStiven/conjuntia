"""Tables of notifications, in the `notifications` schema. Rows, not the domain."""

from __future__ import annotations

from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, MetaData, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from mi_conjunto.notifications.domain.notification import BODY_MAX_LENGTH, SUBJECT_MAX_LENGTH
from mi_conjunto.shared.api import NAMING_CONVENTION

SCHEMA: Final = "notifications"

metadata = MetaData(schema=SCHEMA, naming_convention=NAMING_CONVENTION)


class Base(DeclarativeBase):
    metadata = metadata


class SendSlotRow(Base):
    """The next free send slot of each provider: global, like the provider's own limit, so it
    carries no `community_id` (approved 2026-11-22)."""

    __tablename__ = "send_slot"
    __table_args__ = (
        CheckConstraint("provider = btrim(provider) AND provider <> ''", name="provider_not_blank"),
    )

    provider: Mapped[str] = mapped_column(String(50), primary_key=True)
    next_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class NotificationRow(Base):
    """The text of a notification, stored once (approved 2026-11-22); each recipient's job
    carries only its id. Row-level security protects it (see the migration). Append-only:
    the application role inserts and reads, never rewrites or deletes."""

    __tablename__ = "notification"
    __table_args__ = (
        UniqueConstraint("community_id", "id", name="uq_notification_community_id_id"),
        CheckConstraint(
            f"btrim(subject) <> '' AND char_length(subject) <= {SUBJECT_MAX_LENGTH}",
            name="subject_length",
        ),
        CheckConstraint(
            f"btrim(body) <> '' AND char_length(body) <= {BODY_MAX_LENGTH}", name="body_length"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    subject: Mapped[str] = mapped_column(String(SUBJECT_MAX_LENGTH))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
