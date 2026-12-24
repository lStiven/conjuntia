"""Tables of gatehouse, in the `gatehouse` schema. Rows, not the domain.

`unit_id`, `issued_by` and the other ids of other modules carry no foreign key: none crosses a
module. Every table has `community_id`, row-level security forced (see the migration) and
composite foreign keys `(community_id, id)` between its own tables.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Final
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    MetaData,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from mi_conjunto.gatehouse.domain.gate_log import EventKind, Via
from mi_conjunto.gatehouse.domain.visit import (
    NAME_MAX_LENGTH,
    PACKAGE_DESCRIPTION_MAX_LENGTH,
    QrStatus,
)
from mi_conjunto.shared.api import NAMING_CONVENTION

SCHEMA: Final = "gatehouse"

metadata = MetaData(schema=SCHEMA, naming_convention=NAMING_CONVENTION)


class Base(DeclarativeBase):
    metadata = metadata


def _statuses() -> str:
    return ", ".join(repr(status.value) for status in QrStatus)


class GateRow(Base):
    __tablename__ = "gate"
    __table_args__ = (
        UniqueConstraint("community_id", "id", name="uq_gate_community_id_id"),
        UniqueConstraint("community_id", "name", name="uq_gate_community_name"),
        CheckConstraint(
            f"name = btrim(name) AND char_length(name) BETWEEN 1 AND {NAME_MAX_LENGTH}",
            name="name_clean",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    name: Mapped[str] = mapped_column(String(NAME_MAX_LENGTH))


class VisitorRow(Base):
    """The only table with a visitor's personal data. Erasing sets name, document and its HMAC
    to NULL and `erased_at`; the row stays (history is not hard-deleted) and the application
    role has no `DELETE`."""

    __tablename__ = "visitor"
    __table_args__ = (
        UniqueConstraint("community_id", "id", name="uq_visitor_community_id_id"),
        CheckConstraint(
            f"name IS NULL OR char_length(name) BETWEEN 1 AND {NAME_MAX_LENGTH}",
            name="name_length",
        ),
        CheckConstraint("(erased_at IS NULL) = (name IS NOT NULL)", name="erased_has_no_name"),
        CheckConstraint(
            "erased_at IS NULL OR (document IS NULL AND document_hmac IS NULL)",
            name="erased_has_no_document",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    name: Mapped[str | None] = mapped_column(String(NAME_MAX_LENGTH))
    document: Mapped[str | None] = mapped_column(String(20))
    document_hmac: Mapped[str | None] = mapped_column(String(64))
    erased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VisitQrRow(Base):
    """Never deleted; only voided (the application role may update `status`, `voided_at` and
    `void_reason`, nothing else)."""

    __tablename__ = "visit_qr"
    __table_args__ = (
        UniqueConstraint("community_id", "id", name="uq_visit_qr_community_id_id"),
        ForeignKeyConstraint(
            ["community_id", "visitor_id"],
            [f"{SCHEMA}.visitor.community_id", f"{SCHEMA}.visitor.id"],
            name="fk_visit_qr_community_id_visitor",
        ),
        CheckConstraint(f"status IN ({_statuses()})", name="status_known"),
        CheckConstraint("(status = 'void') = (voided_at IS NOT NULL)", name="void_has_instant"),
        # The caps and the lists ask: this unit's active codes.
        Index("ix_visit_qr_community_id_unit_id", "community_id", "unit_id", "valid_on"),
        # The rate limits ask: what this person (or address) issued since an instant.
        Index("ix_visit_qr_community_id_issued_by", "community_id", "issued_by", "issued_at"),
        Index("ix_visit_qr_community_id_issued_ip", "community_id", "issued_ip", "issued_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    unit_id: Mapped[UUID]
    visitor_id: Mapped[UUID]
    issued_by: Mapped[UUID]
    valid_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(8))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(String(100))
    # An HMAC of the client's address, never the address itself.
    issued_ip: Mapped[str | None] = mapped_column(String(32))


class QrEntryRow(Base):
    """One entry per code: the unique constraint is the rule. Insert-only."""

    __tablename__ = "qr_entry"
    __table_args__ = (
        UniqueConstraint("community_id", "qr_id", name="uq_qr_entry_community_qr"),
        ForeignKeyConstraint(
            ["community_id", "qr_id"],
            [f"{SCHEMA}.visit_qr.community_id", f"{SCHEMA}.visit_qr.id"],
            name="fk_qr_entry_community_id_visit_qr",
        ),
        ForeignKeyConstraint(
            ["community_id", "gate_id"],
            [f"{SCHEMA}.gate.community_id", f"{SCHEMA}.gate.id"],
            name="fk_qr_entry_community_id_gate",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    qr_id: Mapped[UUID]
    gate_id: Mapped[UUID]
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TemporaryPassRow(Base):
    """Never deleted; only voided (same three columns as a QR). It admits many entries, so
    nothing here counts them: the gate log (M10.3) records each one."""

    __tablename__ = "temporary_pass"
    __table_args__ = (
        UniqueConstraint("community_id", "id", name="uq_temporary_pass_community_id_id"),
        ForeignKeyConstraint(
            ["community_id", "visitor_id"],
            [f"{SCHEMA}.visitor.community_id", f"{SCHEMA}.visitor.id"],
            name="fk_temporary_pass_community_id_visitor",
        ),
        CheckConstraint(f"status IN ({_statuses()})", name="status_known"),
        CheckConstraint("(status = 'void') = (voided_at IS NOT NULL)", name="void_has_instant"),
        CheckConstraint("valid_until > valid_from", name="window_not_empty"),
        CheckConstraint("days BETWEEN 1 AND 2", name="days_known"),
        Index("ix_temporary_pass_community_id_unit_id", "community_id", "unit_id", "valid_until"),
        Index("ix_temporary_pass_community_id_issued_by", "community_id", "issued_by", "issued_at"),
        Index("ix_temporary_pass_community_id_issued_ip", "community_id", "issued_ip", "issued_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    unit_id: Mapped[UUID]
    visitor_id: Mapped[UUID]
    issued_by: Mapped[UUID]
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    days: Mapped[int] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(String(8))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(String(100))
    # An HMAC of the client's address, never the address itself.
    issued_ip: Mapped[str | None] = mapped_column(String(32))


class ShortCodeFailureRow(Base):
    """A short code typed at the gate that matched nothing: what the limit counts and the trace
    of who tried. Insert-only, and never the digits typed."""

    __tablename__ = "short_code_failure"
    __table_args__ = (
        Index("ix_short_code_failure_unit", "community_id", "unit_id", "failed_at"),
        Index("ix_short_code_failure_account", "community_id", "account_id", "failed_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    unit_id: Mapped[UUID]
    account_id: Mapped[UUID]
    failed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def _values(enum: type[EventKind] | type[Via]) -> str:
    return ", ".join(repr(member.value) for member in enum)


class GateEventRow(Base):
    """The pending gate log: written with the entry, moved to DynamoDB by a job. Insert-only;
    the application role may update only `delivered_at`. `visitor_ref` is the opaque id of a
    visitor row, so erasing a person never edits the log."""

    __tablename__ = "gate_event"
    __table_args__ = (
        UniqueConstraint("community_id", "id", name="uq_gate_event_community_id_id"),
        ForeignKeyConstraint(
            ["community_id", "gate_id"],
            [f"{SCHEMA}.gate.community_id", f"{SCHEMA}.gate.id"],
            name="fk_gate_event_community_id_gate",
        ),
        ForeignKeyConstraint(
            ["community_id", "visitor_ref"],
            [f"{SCHEMA}.visitor.community_id", f"{SCHEMA}.visitor.id"],
            name="fk_gate_event_community_id_visitor",
        ),
        CheckConstraint(f"kind IN ({_values(EventKind)})", name="kind_known"),
        CheckConstraint(f"via IN ({_values(Via)})", name="via_known"),
        CheckConstraint(
            "(via = 'authorized') = (authorised_by IS NOT NULL)", name="authorised_by_matches_via"
        ),
        CheckConstraint(
            "(kind IN ('package', 'handover')) = (via = 'package')",
            name="package_kind_matches_via",
        ),
        CheckConstraint(
            "delivered_at IS NULL OR delivered_at >= occurred_at", name="delivered_after_event"
        ),
        # An intercom visitor who leaves is found by unit (then by the visitor's document).
        Index("ix_gate_event_unit", "community_id", "unit_id", "occurred_at"),
        # The worker's and the operator's question: what is still pending.
        Index(
            "ix_gate_event_pending",
            "community_id",
            "occurred_at",
            postgresql_where=text("delivered_at IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    gate_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(8))
    via: Mapped[str] = mapped_column(String(10))
    unit_id: Mapped[UUID]
    visitor_ref: Mapped[UUID | None]
    document_hmac: Mapped[str | None] = mapped_column(String(64))
    authorised_by: Mapped[UUID | None]
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PackageRow(Base):
    """A package left at the gate. Never deleted; the application role may update only the three
    columns of its delivery."""

    __tablename__ = "package"
    __table_args__ = (
        UniqueConstraint("community_id", "id", name="uq_package_community_id_id"),
        ForeignKeyConstraint(
            ["community_id", "gate_id"],
            [f"{SCHEMA}.gate.community_id", f"{SCHEMA}.gate.id"],
            name="fk_package_community_id_gate",
        ),
        CheckConstraint(
            f"description = btrim(description) AND char_length(description) "
            f"BETWEEN 1 AND {PACKAGE_DESCRIPTION_MAX_LENGTH}",
            name="description_clean",
        ),
        CheckConstraint(
            "(delivered_at IS NULL) = (delivered_to IS NULL) "
            "AND (delivered_at IS NULL) = (delivered_by IS NULL)",
            name="delivery_complete",
        ),
        CheckConstraint(
            "delivered_at IS NULL OR delivered_at >= received_at", name="delivered_after_received"
        ),
        Index("ix_package_community_id_unit_id", "community_id", "unit_id", "received_at"),
        Index(
            "ix_package_pending",
            "community_id",
            "received_at",
            postgresql_where=text("delivered_at IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    unit_id: Mapped[UUID]
    gate_id: Mapped[UUID]
    description: Mapped[str] = mapped_column(String(PACKAGE_DESCRIPTION_MAX_LENGTH))
    received_by: Mapped[UUID]
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_to: Mapped[UUID | None]
    delivered_by: Mapped[UUID | None]
