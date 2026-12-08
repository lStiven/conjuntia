"""Postgres adapters of account_status.

Row-level security is the first isolation layer; every query also filters by community. They
work inside the caller's session and transaction and never commit.
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from mi_conjunto.account_status.adapters.tables import OutstandingItemRow
from mi_conjunto.account_status.domain.item import ItemId, ItemKind, OutstandingItem
from mi_conjunto.communities.api import CommunityId, UnitId, unit_coefficients, unit_ids_by_key


def _to_domain(row: OutstandingItemRow) -> OutstandingItem:
    return OutstandingItem(
        id=ItemId(row.id),
        community_id=CommunityId(row.community_id),
        unit_id=UnitId(row.unit_id),
        kind=ItemKind(row.kind),
        reason=row.reason,
        incurred_on=row.incurred_on,
        valid_from=row.valid_from,
        valid_until=row.valid_until,
        opened_by=row.opened_by,
        opened_by_platform=row.opened_by_platform,
        closed_by=row.closed_by,
        closed_by_platform=row.closed_by_platform,
    )


class PostgresItemRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, item: OutstandingItem) -> None:
        self._session.add(
            OutstandingItemRow(
                id=item.id,
                community_id=item.community_id,
                unit_id=item.unit_id,
                kind=item.kind.value,
                reason=item.reason,
                incurred_on=item.incurred_on,
                valid_from=item.valid_from,
                valid_until=item.valid_until,
                opened_by=item.opened_by,
                opened_by_platform=item.opened_by_platform,
                closed_by=item.closed_by,
                closed_by_platform=item.closed_by_platform,
            )
        )
        self._session.flush()

    def get(self, community_id: CommunityId, item_id: ItemId) -> OutstandingItem | None:
        row = self._session.scalars(
            select(OutstandingItemRow).where(
                OutstandingItemRow.community_id == community_id, OutstandingItemRow.id == item_id
            )
        ).one_or_none()
        return None if row is None else _to_domain(row)

    def close(
        self,
        community_id: CommunityId,
        item_id: ItemId,
        at: datetime,
        by: UUID,
        by_platform: bool = False,
    ) -> OutstandingItem | None:
        # One conditional statement: of two closings at once, one matches the open row.
        row = self._session.scalars(
            update(OutstandingItemRow)
            .where(
                OutstandingItemRow.community_id == community_id,
                OutstandingItemRow.id == item_id,
                OutstandingItemRow.valid_until.is_(None),
            )
            .values(
                valid_until=func.greatest(at, OutstandingItemRow.valid_from),
                closed_by=by,
                closed_by_platform=by_platform,
            )
            .returning(OutstandingItemRow)
            .execution_options(populate_existing=True)
        ).one_or_none()
        return None if row is None else _to_domain(row)

    def close_open(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        kind: ItemKind | None,
        at: datetime,
        by: UUID,
        by_platform: bool,
    ) -> int:
        statement = (
            update(OutstandingItemRow)
            .where(
                OutstandingItemRow.community_id == community_id,
                OutstandingItemRow.unit_id == unit_id,
                OutstandingItemRow.valid_until.is_(None),
            )
            .values(
                valid_until=func.greatest(at, OutstandingItemRow.valid_from),
                closed_by=by,
                closed_by_platform=by_platform,
            )
            .returning(OutstandingItemRow.id)
        )
        if kind is not None:
            statement = statement.where(OutstandingItemRow.kind == kind.value)
        return len(self._session.execute(statement).all())

    def of_unit(self, community_id: CommunityId, unit_id: UnitId) -> list[OutstandingItem]:
        rows = self._session.scalars(
            select(OutstandingItemRow)
            .where(
                OutstandingItemRow.community_id == community_id,
                OutstandingItemRow.unit_id == unit_id,
            )
            .order_by(OutstandingItemRow.valid_from.desc(), OutstandingItemRow.id)
        )
        return [_to_domain(row) for row in rows]


class CommunityUnits:
    """Which units exist, asked of `communities` (the only way in)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def exist(self, community_id: CommunityId, unit_ids: Collection[UnitId]) -> frozenset[UnitId]:
        return frozenset(unit_coefficients(self._session, community_id, unit_ids))

    def ids_by_key(
        self, community_id: CommunityId, keys: Collection[tuple[str, str]]
    ) -> dict[tuple[str, str], UnitId]:
        return unit_ids_by_key(self._session, community_id, keys)


class ManualAccountStatus:
    """The account status as administrators record it: a unit is in good standing when no
    item counted at the instant. Reads by dates only, so it never depends on a process that
    ran at that time."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._units = CommunityUnits(session)

    def in_good_standing(
        self, community_id: CommunityId, unit_ids: Collection[UnitId], at: datetime
    ) -> frozenset[UnitId]:
        existing = self._units.exist(community_id, unit_ids)
        if not existing:
            return frozenset()
        owing = self._session.scalars(
            select(OutstandingItemRow.unit_id)
            .where(
                OutstandingItemRow.community_id == community_id,
                OutstandingItemRow.unit_id.in_(existing),
                OutstandingItemRow.valid_from <= at,
                or_(OutstandingItemRow.valid_until.is_(None), OutstandingItemRow.valid_until > at),
            )
            .distinct()
        )
        return existing - {UnitId(unit_id) for unit_id in owing}
