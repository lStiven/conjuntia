"""Ports of communities: what the use cases need from the outside world."""

from __future__ import annotations

from typing import Protocol

from mi_conjunto.communities.domain.community import Community, CommunityId


class CommunityRepository(Protocol):
    def add(self, community: Community) -> bool:
        """False when the NIT is already registered; the database decides atomically."""
        ...

    def get(self, community_id: CommunityId) -> Community | None: ...
