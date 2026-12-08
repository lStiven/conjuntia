"""UnitRepository on Postgres.

Row-level security is the first isolation layer; every query also filters by
community explicitly, so a missing or wrong context can never widen a result.
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import UTC
from decimal import Decimal

from sqlalchemy import select, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from mi_conjunto.communities.adapters.tables import UnitRow
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.unit import Unit, UnitBusy, UnitId

# How long `lock` waits for another change to the same unit before giving up.
UNIT_LOCK_TIMEOUT_MS = 5_000
LOCK_NOT_AVAILABLE = "55P03"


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

    def ids_by_key(
        self, community_id: CommunityId, keys: Collection[tuple[str, str]]
    ) -> dict[tuple[str, str], UnitId]:
        if not keys:
            return {}
        rows = self._session.execute(
            select(UnitRow.tower, UnitRow.number, UnitRow.id).where(
                UnitRow.community_id == community_id,
                tuple_(UnitRow.tower, UnitRow.number).in_(list(keys)),
            )
        )
        return {(tower, number): UnitId(unit_id) for tower, number, unit_id in rows}

    def get(self, community_id: CommunityId, unit_id: UnitId) -> Unit | None:
        row = self._session.scalars(
            select(UnitRow).where(UnitRow.community_id == community_id, UnitRow.id == unit_id)
        ).one_or_none()
        return None if row is None else _to_domain(row)

    def lock(
        self, community_id: CommunityId, unit_id: UnitId, timeout_ms: int = UNIT_LOCK_TIMEOUT_MS
    ) -> bool:
        """Locks the unit's row until the transaction ends; `False` if it is not visible.

        `FOR NO KEY UPDATE`: other modules' foreign keys to the unit (`KEY SHARE`) do not
        wait for it, but a second lock of the same unit, or a coefficient update, does.
        """
        previous = self._session.execute(
            text("SELECT current_setting('lock_timeout')")
        ).scalar_one()
        self._session.execute(
            text("SELECT set_config('lock_timeout', :ms, true)"), {"ms": f"{timeout_ms}ms"}
        )
        try:
            found = self._session.execute(
                select(UnitRow.id)
                .where(UnitRow.community_id == community_id, UnitRow.id == unit_id)
                .with_for_update(key_share=True)
            ).scalar_one_or_none()
        except OperationalError as error:
            if getattr(error.orig, "sqlstate", None) == LOCK_NOT_AVAILABLE:
                raise UnitBusy("Another change to this unit is in progress") from error
            raise
        # Back to the timeout the transaction had (after a failure it is aborted anyway).
        self._session.execute(
            text("SELECT set_config('lock_timeout', :previous, true)"), {"previous": previous}
        )
        return found is not None

    def labels(
        self, community_id: CommunityId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, tuple[str, str]]:
        """`(tower, number)` of each unit asked for; unknown ids are absent."""
        rows = self._session.execute(
            select(UnitRow.id, UnitRow.tower, UnitRow.number).where(
                UnitRow.community_id == community_id, UnitRow.id.in_(unit_ids)
            )
        )
        return {UnitId(row.id): (row.tower, row.number) for row in rows}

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
