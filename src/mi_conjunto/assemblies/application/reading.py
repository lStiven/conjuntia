"""Who reads assemblies (author, 2026-12-28): the one rule behind every `GET` of the module that
is not the convener's alone.

Whoever convenes and every owner of a unit of the community read them all. Anyone else related
to a unit reads only the assemblies where they hold a proxy that counts; any other one answers
like a missing one. A member with no unit who does not convene is refused.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from mi_conjunto.assemblies.application.ports import (
    AssemblyNotFound,
    AssemblyRepository,
    Owners,
    ProxyRepository,
)
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId
from mi_conjunto.assemblies.domain.proxy import Proxy
from mi_conjunto.assemblies.domain.refusal import AssemblyReason, Refusal
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import Clock


class MayNotRead(Refusal):
    reason = AssemblyReason.MAY_NOT_READ

    def __init__(self) -> None:
        super().__init__("Only a person related to a unit, or the convener, reads assemblies")


@dataclass(frozen=True, slots=True)
class Reader:
    """Who asks, from what they hold at the request's instant."""

    person_id: UUID | None  # `None` for a platform administrator
    convenes: bool
    related: bool  # to any unit: owner, tenant or household
    owned: frozenset[UnitId]


@dataclass(frozen=True, slots=True)
class Reading:
    assemblies: AssemblyRepository
    proxies: ProxyRepository
    owners: Owners
    clock: Clock

    def assembly(
        self, community_id: CommunityId, assembly_id: AssemblyId, reader: Reader
    ) -> Assembly:
        """Raises `MayNotRead`, or `AssemblyNotFound` when it does not exist or is not one this
        reader may know about."""
        if not self._reads_all(reader) and not self.held(community_id, reader, assembly_id):
            raise AssemblyNotFound("Assembly not found")
        found = self.assemblies.get(community_id, assembly_id)
        if found is None:
            raise AssemblyNotFound("Assembly not found")
        return found

    def list(self, community_id: CommunityId, reader: Reader, limit: int) -> Sequence[Assembly]:
        """The ones they may read, the latest meeting first. Raises `MayNotRead`."""
        if self._reads_all(reader):
            return self.assemblies.list(community_id, limit)
        held = {AssemblyId(proxy.assembly_id) for proxy in self.held(community_id, reader)}
        return self.assemblies.list(community_id, limit, held)

    def held(
        self, community_id: CommunityId, reader: Reader, assembly_id: AssemblyId | None = None
    ) -> Sequence[Proxy]:
        """The proxies they hold that count (of one assembly, or of all): granted, and by
        someone who still owns the unit, even before the reaction that voids them has run."""
        if reader.person_id is None:
            return []
        now = self.clock.now()
        return [
            proxy
            for proxy in self.proxies.granted_to(community_id, reader.person_id, assembly_id)
            if self.owners.is_owner(community_id, proxy.grantor_person, proxy.unit_id, now)
        ]

    @staticmethod
    def _reads_all(reader: Reader) -> bool:
        if not reader.related and not reader.convenes:
            raise MayNotRead
        return reader.convenes or bool(reader.owned)
