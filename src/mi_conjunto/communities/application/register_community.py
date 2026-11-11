"""Use case: register a new community.

Only the platform administrator may run it (module rule). That check belongs to
the route, which does not exist yet because `identity` has no permissions yet.
The caller owns the transaction: this use case never commits.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID, uuid4

from mi_conjunto.communities.application.ports import CommunityRepository
from mi_conjunto.communities.domain.community import Community, CommunityId
from mi_conjunto.communities.domain.nit import Nit
from mi_conjunto.shared.api import Clock, DomainError


class NitAlreadyRegistered(DomainError):
    """Another community already has this NIT."""


@dataclass(frozen=True, slots=True)
class RegisterCommunityCommand:
    name: str
    nit: str
    city: str
    address: str


class RegisterCommunity:
    def __init__(
        self,
        communities: CommunityRepository,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._communities = communities
        self._clock = clock
        self._new_id = new_id

    def __call__(self, command: RegisterCommunityCommand) -> Community:
        community = Community.register(
            id=CommunityId(self._new_id()),
            name=command.name,
            nit=Nit.parse(command.nit),
            city=command.city,
            address=command.address,
            now=self._clock.now(),
        )
        if not self._communities.add(community):
            raise NitAlreadyRegistered(f"NIT {community.nit} is already registered")
        return community
