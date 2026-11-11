"""Ports of communities: what the use cases need from the outside world."""

from __future__ import annotations

from typing import Protocol

from mi_conjunto.communities.domain.community import Community, CommunityId


class CommunityRepository(Protocol):
    def add(self, community: Community) -> bool:
        """Saves the community unless its NIT is already registered.

        Returns False, without raising, when the NIT exists: the database decides
        atomically, so two simultaneous registrations cannot both succeed.
        """
        ...

    def get(self, community_id: CommunityId) -> Community | None: ...
