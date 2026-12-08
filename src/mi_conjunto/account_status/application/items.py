"""Use cases on outstanding items. Nothing commits here: the route does, once."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from uuid import UUID, uuid4

from mi_conjunto.account_status.application.ports import (
    ItemNotFound,
    ItemRepository,
    UnitDirectory,
    UnitNotFound,
)
from mi_conjunto.account_status.domain.item import (
    ItemAlreadyClosed,
    ItemId,
    ItemKind,
    OutstandingItem,
)
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import Clock


class Items:
    def __init__(
        self,
        items: ItemRepository,
        units: UnitDirectory,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._items = items
        self._units = units
        self._clock = clock
        self._new_id = new_id

    def mark(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        *,
        kind: ItemKind,
        reason: str,
        incurred_on: date,
        by: UUID,
        by_platform: bool = False,
    ) -> OutstandingItem:
        item = OutstandingItem.open(
            id=ItemId(self._new_id()),
            community_id=community_id,
            unit_id=unit_id,
            kind=kind,
            reason=reason,
            incurred_on=incurred_on,
            now=self._clock.now(),
            by=by,
            by_platform=by_platform,
        )
        if not self._units.exist(community_id, [unit_id]):
            raise UnitNotFound("Unit not found")
        self._items.add(item)
        return item

    def close(
        self,
        community_id: CommunityId,
        item_id: ItemId,
        *,
        by: UUID,
        by_platform: bool = False,
    ) -> OutstandingItem:
        now = self._clock.now()
        closed = self._items.close(community_id, item_id, now, by, by_platform)
        if closed is not None:
            return closed
        existing = self._items.get(community_id, item_id)
        if existing is None:
            raise ItemNotFound("Item not found")
        raise ItemAlreadyClosed("The item is already closed")

    def of_unit(self, community_id: CommunityId, unit_id: UnitId) -> list[OutstandingItem]:
        if not self._units.exist(community_id, [unit_id]):
            raise UnitNotFound("Unit not found")
        return self._items.of_unit(community_id, unit_id)
