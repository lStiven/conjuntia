"""Tables of assemblies, in the `assemblies` schema. Rows, not the domain.

`convened_by` and the other ids of other modules carry no foreign key: none crosses a module.
Every table has `community_id`, row-level security forced (see the migration) and composite
foreign keys `(community_id, id)` between its own tables.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Final
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from mi_conjunto.assemblies.domain.assembly import (
    IDEMPOTENCY_KEY_MAX_LENGTH,
    LOCATION_MAX_LENGTH,
    TITLE_MAX_LENGTH,
    AssemblyStatus,
)
from mi_conjunto.assemblies.domain.question import TEXT_MAX_LENGTH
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
        CheckConstraint(
            "status <> 'open' OR (opened_at IS NOT NULL AND rules IS NOT NULL "
            "AND units_confirmed IS NOT NULL AND coefficient_total IS NOT NULL "
            "AND attendance_seed IS NOT NULL)",
            name="open_has_its_copy",
        ),
        CheckConstraint("status <> 'closed' OR closed_at IS NOT NULL", name="closed_has_its_end"),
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
    # Written once, when the assembly opens: what it copied (rule 16) and what was confirmed.
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rules: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    units_confirmed: Mapped[int | None]
    coefficient_total: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    attendance_seed: Mapped[bytes | None] = mapped_column(LargeBinary)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AssemblyUnitRow(Base):
    """The copy of one unit taken when the assembly opens: its coefficient and whether it may
    vote. Insert-only (the application role has no `UPDATE` or `DELETE`): quorum, votes and
    results read this table and never `communities`."""

    __tablename__ = "assembly_unit"
    __table_args__ = (
        ForeignKeyConstraint(
            ["community_id", "assembly_id"],
            [f"{SCHEMA}.assembly.community_id", f"{SCHEMA}.assembly.id"],
            name="fk_assembly_unit_community_id_assembly",
        ),
        CheckConstraint("coefficient > 0 AND coefficient <= 100", name="coefficient_range"),
    )

    community_id: Mapped[UUID] = mapped_column(primary_key=True)
    assembly_id: Mapped[UUID] = mapped_column(primary_key=True)
    unit_id: Mapped[UUID] = mapped_column(primary_key=True)
    coefficient: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    may_vote: Mapped[bool]


class ProxyCodeRow(Base):
    """The code a resident gives to be named a proxy holder: one per person, the latest only.
    The application role has no `DELETE`, and `UPDATE` only on the code and its two instants."""

    __tablename__ = "proxy_code"
    __table_args__ = (
        UniqueConstraint("community_id", "code", name="uq_proxy_code_community_id_code"),
    )

    community_id: Mapped[UUID] = mapped_column(primary_key=True)
    person_id: Mapped[UUID] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProxyRow(Base):
    """A proxy is ended (`revoked` or `void`), never deleted: the application role has no
    `DELETE`, and `UPDATE` only on the columns that end it."""

    __tablename__ = "proxy"
    __table_args__ = (
        ForeignKeyConstraint(
            ["community_id", "assembly_id"],
            [f"{SCHEMA}.assembly.community_id", f"{SCHEMA}.assembly.id"],
            name="fk_proxy_community_id_assembly",
        ),
        UniqueConstraint("community_id", "id", name="uq_proxy_community_id_id"),
        CheckConstraint("status IN ('granted', 'revoked', 'void')", name="status_known"),
        CheckConstraint("grantor_person <> grantee_person", name="not_to_oneself"),
        CheckConstraint("(status = 'granted') = (ended_at IS NULL)", name="ended_when_not_granted"),
        # One proxy granted per unit and assembly (held by PostgreSQL under concurrency).
        Index(
            "uq_proxy_granted_unit",
            "community_id",
            "assembly_id",
            "unit_id",
            unique=True,
            postgresql_where=text("status = 'granted'"),
        ),
        # What counts a grantee's proxies, and what an `OwnerRemoved` reaction voids.
        Index(
            "ix_proxy_granted_grantee",
            "community_id",
            "assembly_id",
            "grantee_person",
            postgresql_where=text("status = 'granted'"),
        ),
        Index(
            "ix_proxy_granted_grantor",
            "community_id",
            "grantor_person",
            "unit_id",
            postgresql_where=text("status = 'granted'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    assembly_id: Mapped[UUID]
    unit_id: Mapped[UUID]
    grantor_person: Mapped[UUID]
    grantee_person: Mapped[UUID]
    status: Mapped[str] = mapped_column(String(8))
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    granted_by: Mapped[UUID]
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_by: Mapped[UUID | None]


class QuestionRow(Base):
    """A question is opened and closed, never deleted or reopened. Only the columns that move
    it along can be updated by the application role."""

    __tablename__ = "question"
    __table_args__ = (
        ForeignKeyConstraint(
            ["community_id", "assembly_id"],
            [f"{SCHEMA}.assembly.community_id", f"{SCHEMA}.assembly.id"],
            name="fk_question_community_id_assembly",
        ),
        UniqueConstraint("community_id", "id", name="uq_question_community_id_id"),
        UniqueConstraint(
            "community_id",
            "assembly_id",
            "position",
            name="uq_question_community_assembly_position",
        ),
        CheckConstraint(
            f"text = btrim(text) AND char_length(text) BETWEEN 1 AND {TEXT_MAX_LENGTH}",
            name="text_clean",
        ),
        CheckConstraint("majority IN ('simple', 'qualified')", name="majority_known"),
        CheckConstraint("ballot IN ('open', 'secret')", name="ballot_known"),
        CheckConstraint("status IN ('draft', 'open', 'closed')", name="status_known"),
        CheckConstraint(
            "status = 'draft' OR (opened_at IS NOT NULL AND quorum_coefficient IS NOT NULL)",
            name="started_has_its_quorum",
        ),
        CheckConstraint("(status = 'closed') = (closed_at IS NOT NULL)", name="closed_has_its_end"),
        # One question open at a time in an assembly (held by PostgreSQL).
        Index(
            "uq_question_open",
            "community_id",
            "assembly_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    assembly_id: Mapped[UUID]
    position: Mapped[int]
    text: Mapped[str] = mapped_column(String(TEXT_MAX_LENGTH))
    majority: Mapped[str] = mapped_column(String(9))
    ballot: Mapped[str] = mapped_column(String(6))
    status: Mapped[str] = mapped_column(String(6))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    quorum_coefficient: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    # The official result, saved when the question closes (M11.5).
    result: Mapped[dict[str, object] | None] = mapped_column(JSONB)


class VoteRow(Base):
    """An open ballot's vote: written once, never changed or deleted."""

    __tablename__ = "vote"
    __table_args__ = (
        ForeignKeyConstraint(
            ["community_id", "question_id"],
            [f"{SCHEMA}.question.community_id", f"{SCHEMA}.question.id"],
            name="fk_vote_community_id_question",
        ),
        CheckConstraint("option IN ('yes', 'no', 'blank')", name="option_known"),
    )

    community_id: Mapped[UUID] = mapped_column(primary_key=True)
    question_id: Mapped[UUID] = mapped_column(primary_key=True)
    unit_id: Mapped[UUID] = mapped_column(primary_key=True)
    representative_person: Mapped[UUID]
    option: Mapped[str] = mapped_column(String(5))


class ParticipationRow(Base):
    """A secret ballot's participation: who voted, never what. Neither this table nor `tally`
    has a timestamp, so nothing orders the two and nothing links a unit to an option."""

    __tablename__ = "participation"
    __table_args__ = (
        ForeignKeyConstraint(
            ["community_id", "question_id"],
            [f"{SCHEMA}.question.community_id", f"{SCHEMA}.question.id"],
            name="fk_participation_community_id_question",
        ),
    )

    community_id: Mapped[UUID] = mapped_column(primary_key=True)
    question_id: Mapped[UUID] = mapped_column(primary_key=True)
    unit_id: Mapped[UUID] = mapped_column(primary_key=True)
    representative_person: Mapped[UUID]


class TallyRow(Base):
    """A secret ballot's totals per option: no unit, no person."""

    __tablename__ = "tally"
    __table_args__ = (
        ForeignKeyConstraint(
            ["community_id", "question_id"],
            [f"{SCHEMA}.question.community_id", f"{SCHEMA}.question.id"],
            name="fk_tally_community_id_question",
        ),
        CheckConstraint("option IN ('yes', 'no', 'blank')", name="option_known"),
        CheckConstraint("votes >= 0 AND coefficient >= 0", name="not_negative"),
    )

    community_id: Mapped[UUID] = mapped_column(primary_key=True)
    question_id: Mapped[UUID] = mapped_column(primary_key=True)
    option: Mapped[str] = mapped_column(String(5), primary_key=True)
    votes: Mapped[int]
    coefficient: Mapped[Decimal] = mapped_column(Numeric(12, 6))


class AttendanceRow(Base):
    """Insert-only: an attendance is never edited or deleted (the application role has neither
    `UPDATE` nor `DELETE`). One per unit and assembly, however many owners arrive."""

    __tablename__ = "attendance"
    __table_args__ = (
        ForeignKeyConstraint(
            ["community_id", "assembly_id"],
            [f"{SCHEMA}.assembly.community_id", f"{SCHEMA}.assembly.id"],
            name="fk_attendance_community_id_assembly",
        ),
        # Only a unit copied when the assembly opened attends (held by PostgreSQL).
        ForeignKeyConstraint(
            ["community_id", "assembly_id", "unit_id"],
            [
                f"{SCHEMA}.assembly_unit.community_id",
                f"{SCHEMA}.assembly_unit.assembly_id",
                f"{SCHEMA}.assembly_unit.unit_id",
            ],
            name="fk_attendance_community_id_assembly_unit",
        ),
        UniqueConstraint(
            "community_id", "assembly_id", "unit_id", name="uq_attendance_community_assembly_unit"
        ),
        UniqueConstraint("community_id", "id", name="uq_attendance_community_id_id"),
        CheckConstraint("method IN ('qr', 'manual')", name="method_known"),
        CheckConstraint("(method = 'qr') = (person_id IS NOT NULL)", name="qr_has_a_person"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    assembly_id: Mapped[UUID]
    unit_id: Mapped[UUID]
    method: Mapped[str] = mapped_column(String(8))
    person_id: Mapped[UUID | None]
    representing_person_id: Mapped[UUID | None]
    registered_by: Mapped[UUID]
    arrived_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MinutesRow(Base):
    """The minutes of a closed assembly, written once: the application role has neither `UPDATE`
    nor `DELETE`. One per assembly, so a repeated job writes nothing more."""

    __tablename__ = "minutes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["community_id", "assembly_id"],
            [f"{SCHEMA}.assembly.community_id", f"{SCHEMA}.assembly.id"],
            name="fk_minutes_community_id_assembly",
        ),
        UniqueConstraint("community_id", "assembly_id", name="uq_minutes_community_assembly"),
        CheckConstraint("octet_length(content) > 0", name="content_not_empty"),
        CheckConstraint("char_length(sha256) = 64", name="sha256_length"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    assembly_id: Mapped[UUID]
    content: Mapped[bytes] = mapped_column(LargeBinary)
    sha256: Mapped[str] = mapped_column(String(64))
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
