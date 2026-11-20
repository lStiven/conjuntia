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
    MetaData,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from mi_conjunto.communities.domain.community import (
    ADDRESS_MAX_LENGTH,
    CITY_MAX_LENGTH,
    NAME_MAX_LENGTH,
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
