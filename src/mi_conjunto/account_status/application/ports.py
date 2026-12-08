"""Ports of account_status."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from mi_conjunto.account_status.domain.item import ItemId, ItemKind, OutstandingItem
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import DomainError


class UnitNotFound(DomainError):
    """The unit does not exist in this community (or is not visible)."""


class ItemNotFound(DomainError):
    """The item does not exist in this community (or is not visible)."""


class ItemRepository(Protocol):
    def add(self, item: OutstandingItem) -> None: ...

    def get(self, community_id: CommunityId, item_id: ItemId) -> OutstandingItem | None: ...

    def close(
        self,
        community_id: CommunityId,
        item_id: ItemId,
        at: datetime,
        by: UUID,
        by_platform: bool = False,
    ) -> OutstandingItem | None:
        """Closes the item if it is still open, in one conditional statement; `None` when it
        was already closed (or is not there), so two closings have one winner."""
        ...

    def close_open(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        kind: ItemKind | None,
        at: datetime,
        by: UUID,
        by_platform: bool,
    ) -> int:
        """Closes every open item of the unit (of that kind, if given) in one statement and
        says how many it closed."""
        ...

    def of_unit(self, community_id: CommunityId, unit_id: UnitId) -> list[OutstandingItem]:
        """Every item of the unit, closed ones included, newest first."""
        ...


class UnitDirectory(Protocol):
    def exist(self, community_id: CommunityId, unit_ids: Collection[UnitId]) -> frozenset[UnitId]:
        """The ones of `unit_ids` that exist in the community."""
        ...

    def ids_by_key(
        self, community_id: CommunityId, keys: Collection[tuple[str, str]]
    ) -> dict[tuple[str, str], UnitId]:
        """The unit of each `(tower, number)`; keys with no unit are absent."""
        ...


class AccountStatusSource(Protocol):
    """Where the account status comes from: today the items administrators record (manual
    adapter); later an accounting service (phase 8). Callers only see `api.in_good_standing`."""

    def in_good_standing(
        self, community_id: CommunityId, unit_ids: Collection[UnitId], at: datetime
    ) -> frozenset[UnitId]:
        """The units of `unit_ids` that exist and had no outstanding item at `at`. An unknown
        unit is never returned (fails closed)."""
        ...


class UploadInProgress(DomainError):
    """Another request holds the same idempotency key right now."""


class KeyReused(DomainError):
    """The idempotency key was used before for a different file."""


@dataclass(frozen=True, slots=True)
class StoredUpload:
    kind: str
    body_sha256: str
    response: dict[str, object]


class UploadRepository(Protocol):
    def lock(self, community_id: CommunityId, key: str) -> None:
        """Waits for any other request with this key (transaction-long); raises
        `UploadInProgress` after a few seconds."""
        ...

    def find(self, community_id: CommunityId, key: str) -> StoredUpload | None: ...

    def add(
        self,
        community_id: CommunityId,
        key: str,
        upload: StoredUpload,
        *,
        by: UUID,
        by_platform: bool,
        at: datetime,
    ) -> None: ...
