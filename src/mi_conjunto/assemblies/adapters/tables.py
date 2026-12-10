"""Tables of assemblies, in the `assemblies` schema. Rows, not the domain.

`convened_by` and the other ids of other modules carry no foreign key: none crosses a module.
Every table has `community_id`, row-level security forced (see the migration) and composite
foreign keys `(community_id, id)` between its own tables.
"""

from __future__ import annotations

from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from mi_conjunto.assemblies.domain.assembly import (
    IDEMPOTENCY_KEY_MAX_LENGTH,
    LOCATION_MAX_LENGTH,
    TITLE_MAX_LENGTH,
    AssemblyStatus,
)
from mi_conjunto.shared.api import NAMING_CONVENTION

SCHEMA: Final = "assemblies"

metadata = MetaData(schema=SCHEMA, naming_convention=NAMING_CONVENTION)


class Base(DeclarativeBase):
    metadata = metadata


def _statuses() -> str:
    return ", ".join(repr(status.value) for status in AssemblyStatus)


class AssemblyRow(Base):
    """Never deleted: a cancelled assembly keeps its row. The application role has no `DELETE`."""

    __tablename__ = "assembly"
    __table_args__ = (
        UniqueConstraint("community_id", "id", name="uq_assembly_community_id_id"),
        CheckConstraint(
            f"title = btrim(title) AND char_length(title) BETWEEN 1 AND {TITLE_MAX_LENGTH}",
            name="title_clean",
        ),
        CheckConstraint(
            f"location IS NULL OR (location = btrim(location) "
            f"AND char_length(location) BETWEEN 1 AND {LOCATION_MAX_LENGTH})",
            name="location_clean",
        ),
        CheckConstraint(f"status IN ({_statuses()})", name="status_known"),
        Index("ix_assembly_community_id_scheduled_at", "community_id", "scheduled_at"),
        # One assembly per key and community; rows older than the key have none.
        Index(
            "uq_assembly_community_idempotency_key",
            "community_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        CheckConstraint(
            "idempotency_key IS NULL OR char_length(idempotency_key) BETWEEN 8 AND 64",
            name="idempotency_key_length",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    title: Mapped[str] = mapped_column(String(TITLE_MAX_LENGTH))
    location: Mapped[str | None] = mapped_column(String(LOCATION_MAX_LENGTH))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))
    convened_by: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    notice_queued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    whatsapp_text: Mapped[str] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(IDEMPOTENCY_KEY_MAX_LENGTH))
