"""Tables of notifications, in the `notifications` schema. Rows, not the domain."""

from __future__ import annotations

from datetime import datetime
from typing import Final

from sqlalchemy import CheckConstraint, DateTime, MetaData, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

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
