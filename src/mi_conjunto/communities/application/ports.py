"""Ports of communities: what the use cases need from the outside world."""

from __future__ import annotations

from typing import Protocol

from mi_conjunto.communities.domain.community import Community, CommunityId
from mi_conjunto.communities.domain.unit import Unit, UnitId


class CommunityRepository(Protocol):
    def add(self, community: Community) -> bool:
        """False when the NIT is already registered; the database decides atomically."""
        ...

    def get(self, community_id: CommunityId) -> Community | None: ...


class UnitRepository(Protocol):
    """Every method is scoped to one community; a foreign unit looks like a missing one."""

    def add(self, unit: Unit) -> bool:
        """False when (community, tower, number) already exists; the database decides."""
        ...

    def get(self, community_id: CommunityId, unit_id: UnitId) -> Unit | None: ...

    def list(self, community_id: CommunityId) -> list[Unit]: ...
