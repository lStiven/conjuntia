"""Tables of communities, in the module's own Postgres schema.

Each module owns a schema named after it, so 'never touch another module's
tables' is also visible in the database. These classes are rows, not the
domain: the repository translates between both, and nothing outside this
module's adapters imports them.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Final
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from mi_conjunto.communities.domain.community import (
    ADDRESS_MAX_LENGTH,
    CITY_MAX_LENGTH,
    NAME_MAX_LENGTH,
)
from mi_conjunto.communities.domain.rules import (
    DEFAULT_TOLERANCE,
    INT_RANGES,
    TOLERANCE_MAX,
    TOLERANCE_MIN,
    LotteryFrequency,
    RuleName,
)
from mi_conjunto.communities.domain.unit import NUMBER_MAX_LENGTH, TOWER_MAX_LENGTH
from mi_conjunto.shared.api import NAMING_CONVENTION

SCHEMA: Final = "communities"

metadata = MetaData(schema=SCHEMA, naming_convention=NAMING_CONVENTION)


class Base(DeclarativeBase):
    metadata = metadata


class CommunityRow(Base):
    __tablename__ = "community"
    __table_args__ = (
        CheckConstraint("name = btrim(name) AND name <> ''", name="name_not_blank"),
        CheckConstraint("city = btrim(city) AND city <> ''", name="city_not_blank"),
        CheckConstraint("address = btrim(address) AND address <> ''", name="address_not_blank"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(NAME_MAX_LENGTH))
    nit: Mapped[str] = mapped_column(String(20), unique=True)
    city: Mapped[str] = mapped_column(String(CITY_MAX_LENGTH))
    address: Mapped[str] = mapped_column(String(ADDRESS_MAX_LENGTH))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UnitRow(Base):
    """Row-level security protects it (see the migration); the composite unique key is the
    target of future composite foreign keys from other community-scoped tables."""

    __tablename__ = "unit"
    __table_args__ = (
        UniqueConstraint("community_id", "tower", "number", name="uq_unit_community_tower_number"),
        UniqueConstraint("community_id", "id", name="uq_unit_community_id_id"),
        CheckConstraint("tower = btrim(tower)", name="tower_trimmed"),
        CheckConstraint("number = btrim(number) AND number <> ''", name="number_not_blank"),
        CheckConstraint("coefficient > 0 AND coefficient <= 100", name="coefficient_range"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID] = mapped_column(ForeignKey(f"{SCHEMA}.community.id"))
    tower: Mapped[str] = mapped_column(String(TOWER_MAX_LENGTH))
    number: Mapped[str] = mapped_column(String(NUMBER_MAX_LENGTH))
    coefficient: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CoefficientChangeRow(Base):
    """Audit of coefficient changes; append-only. Row-level security protects it (see the
    migration). The composite foreign key keeps every change inside its unit's community."""

    __tablename__ = "coefficient_change"
    __table_args__ = (
        ForeignKeyConstraint(
            ["community_id", "unit_id"],
            [f"{SCHEMA}.unit.community_id", f"{SCHEMA}.unit.id"],
            name="fk_coefficient_change_community_id_unit",
        ),
        CheckConstraint(
            "previous_coefficient > 0 AND previous_coefficient <= 100",
            name="previous_coefficient_range",
        ),
        CheckConstraint(
            "new_coefficient > 0 AND new_coefficient <= 100", name="new_coefficient_range"
        ),
        CheckConstraint("previous_coefficient <> new_coefficient", name="coefficient_changed"),
        Index("ix_coefficient_change_community_id_unit_id", "community_id", "unit_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID] = mapped_column(ForeignKey(f"{SCHEMA}.community.id"))
    unit_id: Mapped[UUID]
    previous_coefficient: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    new_coefficient: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    # An identity account id. No foreign key across modules (approved 2026-11-22).
    changed_by: Mapped[UUID]
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    by_platform: Mapped[bool] = mapped_column(server_default=text("false"))


def _in(column: str, values: list[str]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _int_range(rule: RuleName) -> CheckConstraint:
    low, high = INT_RANGES[rule]
    return CheckConstraint(f"{rule} BETWEEN {low} AND {high}", name=f"{rule}_range")


RULE_TEXT_MAX_LENGTH: Final = 20


class CommunityRulesRow(Base):
    """The rules in force for one community; no row means every default. Row-level security
    protects it (see the migration). One row per community: `community_id` is the key."""

    __tablename__ = "community_rules"
    __table_args__ = (
        *(_int_range(rule) for rule in INT_RANGES),
        CheckConstraint(
            _in("lottery_frequency", [f.value for f in LotteryFrequency]),
            name="lottery_frequency_allowed",
        ),
        CheckConstraint(
            f"coefficient_tolerance BETWEEN {TOLERANCE_MIN} AND {TOLERANCE_MAX}",
            name="coefficient_tolerance_range",
        ),
    )

    community_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.community.id"), primary_key=True
    )
    unit_with_outstanding_items_may_vote: Mapped[bool]
    max_proxies_per_person: Mapped[int] = mapped_column(SmallInteger)
    min_notice_days: Mapped[int] = mapped_column(SmallInteger)
    temporary_pass_days: Mapped[int] = mapped_column(SmallInteger)
    tenant_may_enter_lottery: Mapped[bool]
    max_people_per_tenant: Mapped[int] = mapped_column(SmallInteger)
    # Server default for the previous version of the code, like the tolerance below.
    max_tenants_per_unit: Mapped[int] = mapped_column(SmallInteger, server_default="2")
    lottery_frequency: Mapped[str] = mapped_column(String(RULE_TEXT_MAX_LENGTH))
    # A percentage, three decimals. The server default keeps the previous version of the
    # code, which does not write the column, working (migrations stay backward compatible).
    coefficient_tolerance: Mapped[Decimal] = mapped_column(
        Numeric(4, 3), server_default=str(DEFAULT_TOLERANCE)
    )
    # Server defaults, so the previous version of the code keeps working (M10).
    max_active_visitor_qr_per_unit: Mapped[int] = mapped_column(SmallInteger, server_default="10")
    max_active_passes_per_unit: Mapped[int] = mapped_column(SmallInteger, server_default="3")
    # Server defaults too (M11): both are 0, the day of the assembly and no entry limit.
    outstanding_items_deadline_days: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    assembly_entry_limit_minutes: Mapped[int] = mapped_column(SmallInteger, server_default="0")


class RuleChangeRow(Base):
    """Audit of rule changes (rule 16); append-only. Row-level security protects it (see the
    migration). Values are stored as text (`true`, `3`, `yearly`)."""

    __tablename__ = "rule_change"
    __table_args__ = (
        CheckConstraint(_in("rule", [r.value for r in RuleName]), name="rule_known"),
        CheckConstraint("previous_value <> new_value", name="value_changed"),
        Index("ix_rule_change_community_id_changed_at", "community_id", "changed_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID] = mapped_column(ForeignKey(f"{SCHEMA}.community.id"))
    rule: Mapped[str] = mapped_column(String(64))
    previous_value: Mapped[str] = mapped_column(String(RULE_TEXT_MAX_LENGTH))
    new_value: Mapped[str] = mapped_column(String(RULE_TEXT_MAX_LENGTH))
    # An identity account id. No foreign key across modules (approved 2026-11-22).
    changed_by: Mapped[UUID]
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    by_platform: Mapped[bool] = mapped_column(server_default=text("false"))
