"""Fakes shared by the communities unit tests, each one complete against its `Protocol`.

A method a use case must never call raises, so a fake never silently satisfies the port."""

from __future__ import annotations

from datetime import UTC, datetime

from mi_conjunto.communities.application.load_units import LoadInProgress
from mi_conjunto.communities.domain.community import Community, CommunityId
from mi_conjunto.communities.domain.nit import Nit

CREATED_AT = datetime(2026, 3, 1, 15, tzinfo=UTC)


class FakeCommunities:
    """Knows every community, or none. `lock` records that it ran and in which order."""

    def __init__(
        self,
        known: bool = True,
        order: list[str] | None = None,
        busy: bool = False,
    ) -> None:
        self.known = known
        self.busy = busy  # the row is held for longer than the lock timeout
        self.locked = False
        self.order = order if order is not None else []

    def add(self, community: Community) -> bool:
        raise AssertionError("this use case never registers a community")

    def get(self, community_id: CommunityId) -> Community | None:
        if not self.known:
            return None
        return Community.register(
            id=community_id,
            name="Torres del Parque",
            nit=Nit.parse("900123456-8"),
            city="Bogotá",
            address="Calle 26 # 5-60",
            now=CREATED_AT,
        )

    def lock(self, community_id: CommunityId) -> bool:
        if self.busy:
            raise LoadInProgress("Another operation on this community's units is in progress")
        self.locked = self.known
        self.order.append("community")
        return self.known
