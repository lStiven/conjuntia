"""UnitRepository on Postgres.

Row-level security is the first isolation layer; every query also filters by
community explicitly, so a missing or wrong context can never widen a result.
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import UTC
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from mi_conjunto.communities.adapters.tables import UnitRow
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.unit import Unit, UnitId


class PostgresUnitRepository:
    """Works inside the caller's session and transaction; it never commits."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, unit: Unit) -> bool:
        statement = (
            insert(UnitRow)
            .values(
                id=unit.id,
                community_id=unit.community_id,
                tower=unit.tower,
                number=unit.number,
                coefficient=unit.coefficient,
                created_at=unit.created_at,
            )
            .on_conflict_do_nothing(
                index_elements=[UnitRow.community_id, UnitRow.tower, UnitRow.number]
            )
            .returning(UnitRow.id)
        )
        return self._session.execute(statement).scalar_one_or_none() is not None

    def coefficients_by_key(self, community_id: CommunityId) -> dict[tuple[str, str], Decimal]:
        rows = self._session.execute(
            select(UnitRow.tower, UnitRow.number, UnitRow.coefficient).where(
                UnitRow.community_id == community_id
            )
        )
        return {(tower, number): coefficient for tower, number, coefficient in rows}

    def coefficients(
        self, community_id: CommunityId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, Decimal]:
        if not unit_ids:
            return {}
        rows = self._session.execute(
            select(UnitRow.id, UnitRow.coefficient).where(
                UnitRow.community_id == community_id, UnitRow.id.in_(unit_ids)
            )
        )
        return {UnitId(unit_id): coefficient for unit_id, coefficient in rows}

    def get(self, community_id: CommunityId, unit_id: UnitId) -> Unit | None:
        row = self._session.scalars(
            select(UnitRow).where(UnitRow.community_id == community_id, UnitRow.id == unit_id)
        ).one_or_none()
        return None if row is None else _to_domain(row)

    def list(self, community_id: CommunityId) -> list[Unit]:
        rows = self._session.scalars(
            select(UnitRow)
            .where(UnitRow.community_id == community_id)
            .order_by(UnitRow.tower, UnitRow.number)
        )
        return [_to_domain(row) for row in rows]

    def set_coefficient(
        self, community_id: CommunityId, unit_id: UnitId, coefficient: Decimal
    ) -> None:
        self._session.execute(
            update(UnitRow)
            .where(UnitRow.community_id == community_id, UnitRow.id == unit_id)
            .values(coefficient=coefficient)
        )


def _to_domain(row: UnitRow) -> Unit:
    return Unit(
        id=UnitId(row.id),
        community_id=CommunityId(row.community_id),
        tower=row.tower,
        number=row.number,
        coefficient=row.coefficient,
        created_at=row.created_at.astimezone(UTC),
    )
