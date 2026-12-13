"""Tables of residents, in the `residents` schema. Rows, not the domain.

Every table carries `community_id`, row-level security (see the migration) and composite
foreign keys inside the module. `unit_id` has no foreign key to `communities.unit`: no
foreign key crosses modules (as with `changed_by` in communities and `notification` in
notifications); the unit is checked, and locked, through `communities.api.lock_unit`, and
units are never deleted.
"""

from __future__ import annotations

from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    MetaData,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, ExcludeConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from mi_conjunto.residents.domain.change_log import Action
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.person import FULL_NAME_MAX_LENGTH, DocumentType
from mi_conjunto.residents.domain.relations import SLOTS, RelationKind
from mi_conjunto.residents.domain.roles import ROLE_NAME_MAX_LENGTH
from mi_conjunto.shared.api import NAMING_CONVENTION

SCHEMA: Final = "residents"
EMAIL_MAX_LENGTH: Final = 254

metadata = MetaData(schema=SCHEMA, naming_convention=NAMING_CONVENTION)


class Base(DeclarativeBase):
    metadata = metadata


def _in(column: str, values: list[str]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class PersonRow(Base):
    """Never deleted (the application role has no `DELETE`)."""

    __tablename__ = "person"
    __table_args__ = (
        UniqueConstraint("community_id", "id", name="uq_person_community_id_id"),
        # The target of `membership`'s foreign key: a membership names the person's own account.
        UniqueConstraint(
            "community_id", "id", "account_id", name="uq_person_community_id_id_account_id"
        ),
        UniqueConstraint("community_id", "account_id", name="uq_person_community_account"),
        UniqueConstraint(
            "community_id", "document_type", "document_number", name="uq_person_community_document"
        ),
        CheckConstraint(
            "full_name = btrim(full_name) AND full_name <> ''", name="full_name_not_blank"
        ),
        CheckConstraint(
            _in("document_type", [t.value for t in DocumentType]), name="document_type_known"
        ),
        CheckConstraint(
            "(document_type IS NULL) = (document_number IS NULL)", name="document_complete"
        ),
        CheckConstraint("document_number ~ '^[A-Z0-9]{3,20}$'", name="document_number_format"),
        CheckConstraint("is_minor OR document_number IS NOT NULL", name="adult_has_document"),
        CheckConstraint(
            "NOT is_minor OR (account_id IS NULL AND invited_email IS NULL)",
            name="minor_has_no_account",
        ),
        CheckConstraint(
            "is_minor OR account_id IS NOT NULL OR invited_email IS NOT NULL",
            name="adult_reachable",
        ),
        CheckConstraint(
            "invited_email = lower(btrim(invited_email))", name="invited_email_normalized"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    # An identity account id, set when the person is linked (M8.2). No foreign key across
    # modules.
    account_id: Mapped[UUID | None]
    full_name: Mapped[str] = mapped_column(String(FULL_NAME_MAX_LENGTH))
    document_type: Mapped[str | None] = mapped_column(String(3))
    document_number: Mapped[str | None] = mapped_column(String(20))
    is_minor: Mapped[bool] = mapped_column(Boolean)
    invited_email: Mapped[str | None] = mapped_column(String(EMAIL_MAX_LENGTH))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Staff vouched for `invited_email`: only then does an activation link the person.
    link_on_activation: Mapped[bool] = mapped_column(Boolean, server_default=false())


def _slot_ranges() -> str:
    return " OR ".join(
        f"(kind = '{kind.value}' AND slot BETWEEN 1 AND {top})" for kind, top in SLOTS.items()
    )


_RANGE = func.tstzrange(Column("valid_from"), Column("valid_until"))


class PersonUnitRow(Base):
    """A person's relation with a unit over `[valid_from, valid_until)`. Closed by setting
    `valid_until`, never deleted (no `DELETE` for the application role). The exclusions are
    the backstop of the unit lock: two relations of one kind never share a slot at the same
    time, and nobody holds the same kind twice at once. An empty range (a cancelled
    tenancy) overlaps nothing. Both are `DEFERRABLE INITIALLY IMMEDIATE`: a change of several
    rows (a tenancy and its household moved together) defers them while it writes and checks
    them once at the end, so rows trading slots never trip over each other halfway."""

    __tablename__ = "person_unit"
    __table_args__ = (
        UniqueConstraint("community_id", "id", name="uq_person_unit_community_id_id"),
        CheckConstraint(_in("kind", [k.value for k in RelationKind]), name="kind_known"),
        CheckConstraint(_slot_ranges(), name="slot_range"),
        CheckConstraint(
            "(kind = 'household') = (sponsor_person_id IS NOT NULL)", name="sponsor_household_only"
        ),
        CheckConstraint("kind <> 'tenant' OR valid_until IS NOT NULL", name="tenancy_has_end"),
        CheckConstraint(
            "kind = 'tenant' OR ending_confirmed_at IS NULL", name="renewal_mark_tenancy_only"
        ),
        CheckConstraint("valid_until IS NULL OR valid_until >= valid_from", name="valid_range"),
        ForeignKeyConstraint(
            ["community_id", "person_id"],
            [f"{SCHEMA}.person.community_id", f"{SCHEMA}.person.id"],
            name="fk_person_unit_person",
        ),
        ForeignKeyConstraint(
            ["community_id", "sponsor_person_id"],
            [f"{SCHEMA}.person.community_id", f"{SCHEMA}.person.id"],
            name="fk_person_unit_sponsor",
        ),
        ExcludeConstraint(
            (Column("community_id"), "="),
            (Column("unit_id"), "="),
            (Column("kind"), "="),
            (Column("slot"), "="),
            (_RANGE, "&&"),
            name="ex_person_unit_slot",
            using="gist",
            deferrable=True,
            initially="IMMEDIATE",
        ),
        ExcludeConstraint(
            (Column("community_id"), "="),
            (Column("unit_id"), "="),
            (Column("person_id"), "="),
            (Column("kind"), "="),
            (_RANGE, "&&"),
            name="ex_person_unit_person_kind",
            using="gist",
            deferrable=True,
            initially="IMMEDIATE",
        ),
        Index(
            "ix_person_unit_unannounced_end",
            "community_id",
            "valid_until",
            postgresql_where=text(
                "ended_published_at IS NULL AND valid_until IS NOT NULL "
                "AND kind IN ('tenant', 'household')"
            ),
        ),
        Index("ix_person_unit_community_id_unit_id", "community_id", "unit_id"),
        Index("ix_person_unit_community_id_person_id", "community_id", "person_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    person_id: Mapped[UUID]
    unit_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(10))
    slot: Mapped[int] = mapped_column(SmallInteger)
    sponsor_person_id: Mapped[UUID | None]
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The owner marked the tenancy "not renewing" (approved 2026-12-04).
    ending_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When the expiry job announced that this tenancy (or the household that followed it) is
    # over, so each is announced once (`TenancyEnded`).
    ended_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The end date the 90-day notice was sent for: an extension makes it differ, so the new
    # end gets its own notice (`LeaseEnding`).
    renewal_notice_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChangeLogRow(Base):
    """Append-only (no `UPDATE` or `DELETE` for the application role): ids, kinds and
    instants only, never a name or a document."""

    __tablename__ = "change_log"
    __table_args__ = (
        CheckConstraint(_in("action", [a.value for a in Action]), name="action_known"),
        CheckConstraint(
            "kind IS NULL OR " + _in("kind", [k.value for k in RelationKind]), name="kind_known"
        ),
        CheckConstraint(
            "(action IN ('person_registered', 'staff_registered')) = (relation_id IS NULL)",
            name="relation_named",
        ),
        ForeignKeyConstraint(
            ["community_id", "person_id"],
            [f"{SCHEMA}.person.community_id", f"{SCHEMA}.person.id"],
            name="fk_change_log_person",
        ),
        ForeignKeyConstraint(
            ["community_id", "relation_id"],
            [f"{SCHEMA}.person_unit.community_id", f"{SCHEMA}.person_unit.id"],
            name="fk_change_log_relation",
        ),
        Index("ix_change_log_community_id_at", "community_id", "at"),
        # The hourly cap on staff registrations reads only these rows.
        Index(
            "ix_change_log_staff",
            "community_id",
            "at",
            postgresql_where=text("action = 'staff_registered'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The acting identity account. No foreign key across modules.
    by_account: Mapped[UUID]
    action: Mapped[str] = mapped_column(String(30))
    person_id: Mapped[UUID]
    unit_id: Mapped[UUID | None]
    relation_id: Mapped[UUID | None]
    kind: Mapped[str | None] = mapped_column(String(10))
    previous_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    new_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    previous_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    new_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


_CATALOGUE = ", ".join(repr(p.value) for p in Permission)


class RoleRow(Base):
    """A role of one community. Never deleted; the name never changes. The application role may
    update only `permissions` (a custom role's edit, recorded in `role_change`), and a trigger
    refuses any update of a system role: those stay immutable. The name is unique in the
    community whatever its case."""

    __tablename__ = "role"
    __table_args__ = (
        UniqueConstraint("community_id", "id", name="uq_role_community_id_id"),
        CheckConstraint(
            "name = btrim(name) AND name <> '' AND name !~ '\\s\\s'", name="name_clean"
        ),
        CheckConstraint(
            f"cardinality(permissions) >= 1 AND permissions <@ ARRAY[{_CATALOGUE}]::text[]",
            name="permissions_in_catalogue",
        ),
        Index("uq_role_community_name", "community_id", func.lower(Column("name")), unique=True),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    name: Mapped[str] = mapped_column(String(ROLE_NAME_MAX_LENGTH))
    permissions: Mapped[list[str]] = mapped_column(ARRAY(Text))
    system: Mapped[bool] = mapped_column(Boolean)


class RoleChangeRow(Base):
    """Every edit of a custom role's permissions: who, when, before and after. Append-only (the
    application role has `SELECT` and `INSERT` only). The permissions of the role itself are
    the only column of `role` the application role may update, and never on a system role."""

    __tablename__ = "role_change"
    __table_args__ = (
        CheckConstraint(
            f"cardinality(previous_permissions) >= 1 "
            f"AND previous_permissions <@ ARRAY[{_CATALOGUE}]::text[] "
            f"AND cardinality(new_permissions) >= 1 "
            f"AND new_permissions <@ ARRAY[{_CATALOGUE}]::text[]",
            name="permissions_in_catalogue",
        ),
        CheckConstraint("previous_permissions <> new_permissions", name="permissions_changed"),
        ForeignKeyConstraint(
            ["community_id", "role_id"],
            [f"{SCHEMA}.role.community_id", f"{SCHEMA}.role.id"],
            name="fk_role_change_role",
        ),
        Index("ix_role_change_community_id_role_id", "community_id", "role_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    role_id: Mapped[UUID]
    previous_permissions: Mapped[list[str]] = mapped_column(ARRAY(Text))
    new_permissions: Mapped[list[str]] = mapped_column(ARRAY(Text))
    changed_by: Mapped[UUID]  # an identity account id; no foreign key across modules
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    by_platform: Mapped[bool] = mapped_column(server_default=false())


class RoleAssignmentRow(Base):
    """A person holds a role over `[valid_from, valid_until)`. Ended by setting `valid_until`
    (and who ended it), never deleted. Nobody holds the same role twice at once."""

    __tablename__ = "role_assignment"
    __table_args__ = (
        UniqueConstraint("community_id", "id", name="uq_role_assignment_community_id_id"),
        CheckConstraint("valid_until IS NULL OR valid_until >= valid_from", name="valid_range"),
        CheckConstraint("ended_by IS NULL OR valid_until IS NOT NULL", name="ended_has_end"),
        ForeignKeyConstraint(
            ["community_id", "person_id"],
            [f"{SCHEMA}.person.community_id", f"{SCHEMA}.person.id"],
            name="fk_role_assignment_person",
        ),
        ForeignKeyConstraint(
            ["community_id", "role_id"],
            [f"{SCHEMA}.role.community_id", f"{SCHEMA}.role.id"],
            name="fk_role_assignment_role",
        ),
        ExcludeConstraint(
            (Column("community_id"), "="),
            (Column("person_id"), "="),
            (Column("role_id"), "="),
            (_RANGE, "&&"),
            name="ex_role_assignment_person_role",
            using="gist",
        ),
        Index("ix_role_assignment_community_id_person_id", "community_id", "person_id"),
        Index("ix_role_assignment_community_id_role_id", "community_id", "role_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID]
    person_id: Mapped[UUID]
    role_id: Mapped[UUID]
    # Identity account ids. No foreign key across modules.
    granted_by: Mapped[UUID]
    by_platform: Mapped[bool] = mapped_column(server_default=false())  # the platform granted it
    ended_by: Mapped[UUID | None]
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MembershipRow(Base):
    """Which account belongs to which community, as which person: ids only, no personal data.
    Written when a person is linked to an account and never edited or deleted (the application
    role has no `UPDATE` or `DELETE`): a tenant whose lease ended stays a row, and the request
    pipeline answers 404 from the person's relations. Besides the community policy it has a
    `SELECT` policy by the caller's account (the second approved exception of the RLS
    meta-test), so an account finds its communities before any community context exists."""

    __tablename__ = "membership"
    __table_args__ = (
        UniqueConstraint("community_id", "person_id", name="uq_membership_community_person"),
        # The account is part of the key: a person's account cannot change while a membership
        # names it, so the two never drift apart (M8.2c trusts `person_id`).
        ForeignKeyConstraint(
            ["community_id", "person_id", "account_id"],
            [f"{SCHEMA}.person.community_id", f"{SCHEMA}.person.id", f"{SCHEMA}.person.account_id"],
            name="fk_membership_person",
        ),
    )

    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID] = mapped_column(primary_key=True)
    person_id: Mapped[UUID]
