"""Tables of account_status, in the `account_status` schema. Rows, not the domain.

`unit_id` has no foreign key to `communities.unit`: no foreign key crosses modules. The unit is
checked through `communities.api`, and units are never deleted. `opened_by` and `closed_by` are
identity account ids, with no foreign key either.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Final
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, DateTime, Index, MetaData, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from mi_conjunto.account_status.domain.item import REASON_MAX_LENGTH, ItemKind
from mi_conjunto.shared.api import NAMING_CONVENTION

SCHEMA: Final = "account_status"

metadata = MetaData(schema=SCHEMA, naming_convention=NAMING_CONVENTION)


class Base(DeclarativeBase):
    metadata = metadata


def _kinds() -> str:
    return ", ".join(repr(kind.value) for kind in ItemKind)


class OutstandingItemRow(Base):
    """Never deleted (the application role has no `DELETE`) and only closed: it may update
    `valid_until`, `closed_by` and `closed_by_platform`, nothing else (the migration and the
    grants script)."""

    __tablename__ = "outstanding_item"
    __table_args__ = (
        UniqueConstraint("community_id", "id", name="uq_outstanding_item_community_id_id"),
        CheckConstraint(f"kind IN ({_kinds()})", name="kind_known"),
        CheckConstraint(
            f"reason = btrim(reason) AND char_length(reason) BETWEEN 1 AND {REASON_MAX_LENGTH}",
            name="reason_clean",
        ),
        CheckConstraint("valid_until IS NULL OR valid_until >= valid_from", name="valid_range"),
        CheckConstraint("(valid_until IS NULL) = (closed_by IS NULL)", name="closed_has_closer"),
        # The question: which items of these units counted at an instant.
        Index("ix_outstanding_item_community_id_unit_id", "community_id", "unit_id", "valid_from"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    unit_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(String(REASON_MAX_LENGTH))
    incurred_on: Mapped[date] = mapped_column(Date)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    opened_by: Mapped[UUID]
    # Whether the account acted as a platform administrator, which holds every permission.
    opened_by_platform: Mapped[bool]
    closed_by: Mapped[UUID | None]
    closed_by_platform: Mapped[bool]


class CsvUploadRow(Base):
    """A CSV file that was applied, remembered by its idempotency key so that sending it again
    answers the same and changes nothing. Written once, in the transaction that applied the
    file (the application role has no `UPDATE` or `DELETE`)."""

    __tablename__ = "csv_upload"
    __table_args__ = (
        UniqueConstraint("community_id", "key", name="uq_csv_upload_community_key"),
        CheckConstraint("kind IN ('open', 'close')", name="kind_known"),
        CheckConstraint("key ~ '^[A-Za-z0-9_-]{1,64}$'", name="key_format"),
        CheckConstraint("body_sha256 ~ '^[0-9a-f]{64}$'", name="body_sha256_format"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    key: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(5))
    body_sha256: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict[str, object]] = mapped_column(JSONB)
    created_by: Mapped[UUID]
    created_by_platform: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
