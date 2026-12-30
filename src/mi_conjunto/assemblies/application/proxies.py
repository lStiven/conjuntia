"""Granting and revoking proxies (M11.3).

A grant takes the unit's lock (as removing one of its owners does), then a share lock on the
assembly row (an opening waits for it, so a proxy is always ordered before the opening or refused
after it) and then the lock of the grantee's person row, counts what they hold and writes. The
holder is named by the code they gave the owner, or by id when they are related to that same unit,
whom the owner already sees. The partial unique index on `(assembly, unit)` where granted is the
backstop for two simultaneous grants of one unit.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from mi_conjunto.assemblies.application.ports import (
    AssemblyNotFound,
    AssemblyRepository,
    Owners,
    People,
    ProxyCodeRepository,
    ProxyRepository,
    Rules,
    UnitFacts,
)
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId
from mi_conjunto.assemblies.domain.proxy import (
    HolderCode,
    Proxy,
    ProxyId,
    ProxyNotGranted,
    ProxyRefused,
    ProxyStatus,
    SelfProxy,
    UnitAlreadyRepresented,
    check_can_change,
    check_grant,
    owner_reads,
)
from mi_conjunto.assemblies.domain.proxy_code import read_code
from mi_conjunto.assemblies.domain.refusal import AssemblyReason, Refusal
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import Clock, DomainError


class NotAnOwner(Refusal):
    reason = AssemblyReason.NOT_YOUR_UNIT

    def __init__(self) -> None:
        super().__init__("Only an owner of the unit grants a proxy for it")


class NotYourProxy(Refusal):
    reason = AssemblyReason.NOT_YOUR_PROXY

    def __init__(self) -> None:
        super().__init__("Only who granted it or an owner of the unit revokes a proxy")


class HolderNotFound(Refusal):
    """The code or the id names nobody the owner may name. It never says why: a code of a former
    resident, one of another community and a neighbour's id all answer the same."""

    reason = AssemblyReason.HOLDER_NOT_FOUND

    def __init__(self) -> None:
        super().__init__("No proxy holder found with what was given")


class ProxyNotFound(DomainError):
    """No such proxy in this community."""


@dataclass(frozen=True, slots=True)
class NamedProxy:
    """A proxy with what a screen shows of it."""

    proxy: Proxy
    tower: str
    number: str
    grantor_name: str
    grantee_name: str


def _read(code: HolderCode) -> str:
    read = read_code(code)
    if read is None:
        raise HolderNotFound
    return read


@dataclass(frozen=True, slots=True)
class Proxies:
    assemblies: AssemblyRepository
    proxies: ProxyRepository
    codes: ProxyCodeRepository
    owners: Owners
    people: People
    facts: UnitFacts
    rules: Rules
    clock: Clock
    new_id: Callable[[], UUID] = uuid4

    def grant(
        self,
        community_id: CommunityId,
        assembly_id: AssemblyId,
        *,
        unit_id: UnitId,
        grantor_person: UUID,
        holder: UUID | HolderCode,
        by_account: UUID,
    ) -> NamedProxy:
        """An owner names a resident to stand for their unit. Raises `AssemblyNotFound`,
        `ProxyRefused`, `SelfProxy`, `NotAnOwner`, `HolderNotFound`, `UnitInUse` or `HolderBusy`;
        nothing is written then."""
        # Removing an owner takes the same lock and then voids their proxies: a removal waits
        # for this one and voids it, or came first and is seen here (so the clock is read after).
        locked = self.owners.lock(community_id, unit_id)
        now = self.clock.now()
        if not locked or not self.owners.is_owner(community_id, grantor_person, unit_id, now):
            raise NotAnOwner  # before the assembly, which they may not know about
        assembly = self._assembly_shared(community_id, assembly_id)
        check_can_change(assembly)
        grantee_person = self._named_by_owner(community_id, unit_id, holder, now)
        # The count and the write of one grantee's proxies run one at a time.
        if not self.people.lock(community_id, grantee_person):
            raise HolderNotFound
        # A refusal further on undoes this with the transaction: only a proxy spends the code.
        if not isinstance(holder, UUID) and not self.codes.spend(
            community_id, grantee_person, _read(holder), at=now
        ):
            raise HolderNotFound
        held = self.proxies.count_granted_to(community_id, assembly_id, grantee_person)
        check_grant(
            grantor=grantor_person,
            grantee=grantee_person,
            held_by_grantee=held,
            limit=self.rules(community_id).max_proxies_per_person,
        )
        proxy = Proxy(
            id=ProxyId(self.new_id()),
            community_id=community_id,
            assembly_id=assembly_id,
            unit_id=unit_id,
            grantor_person=grantor_person,
            grantee_person=grantee_person,
            status=ProxyStatus.GRANTED,
            granted_at=now,
            granted_by=by_account,
        )
        if not self.proxies.add(proxy):
            raise UnitAlreadyRepresented
        return self._named(community_id, [proxy])[0]

    def holder_name(
        self,
        community_id: CommunityId,
        assembly_id: AssemblyId,
        code: HolderCode,
        *,
        person: UUID,
        owns_a_unit: bool,
    ) -> str:
        """Whose code it is, so an owner confirms it before granting; only while proxies are
        granted. Raises `NotAnOwner`, `AssemblyNotFound`, `ProxiesClosed`, `HolderNotFound` or
        `SelfProxy`."""
        if not owns_a_unit:
            raise NotAnOwner
        assembly = self.assemblies.get(community_id, assembly_id)
        if assembly is None:
            raise AssemblyNotFound("Assembly not found")
        check_can_change(assembly)
        holder = self._person_with(community_id, code)
        if holder == person:
            raise SelfProxy
        if not self.people.can_hold_proxy(community_id, holder, self.clock.now()):
            raise HolderNotFound
        return self.facts.names(community_id, [holder])[holder]

    def revoke(
        self,
        community_id: CommunityId,
        assembly_id: AssemblyId,
        proxy_id: ProxyId,
        *,
        by_person: UUID,
        by_account: UUID,
    ) -> NamedProxy:
        """The grantor or an owner of the unit takes it back, before the assembly opens. An
        assembly that does not exist answers like a proxy that does not."""
        proxy = self.proxies.get(community_id, proxy_id)
        if proxy is None or proxy.assembly_id != assembly_id:
            raise ProxyNotFound("Proxy not found")
        now = self.clock.now()
        if by_person != proxy.grantor_person and not self.owners.is_owner(
            community_id, by_person, proxy.unit_id, now
        ):
            raise NotYourProxy
        if proxy.status is not ProxyStatus.GRANTED:
            raise ProxyNotGranted  # before the assembly: who sold may not know about it any more
        check_can_change(self._assembly_shared(community_id, assembly_id))
        if not self.proxies.end(
            community_id, proxy_id, status=ProxyStatus.REVOKED, at=now, by=by_account
        ):
            raise ProxyNotGranted
        ended = self.proxies.get(community_id, proxy_id)
        assert ended is not None  # it was just read in this transaction
        return self._named(community_id, [ended])[0]

    def every(self, community_id: CommunityId, assembly_id: AssemblyId) -> Sequence[NamedProxy]:
        """Every proxy of the assembly, for whoever convenes."""
        return self._named(community_id, self.proxies.list(community_id, assembly_id))

    def of(
        self,
        community_id: CommunityId,
        assembly: Assembly,
        person: UUID,
        owned: Collection[UnitId],
    ) -> Sequence[NamedProxy]:
        """Those they hold granted and, of the units they own, those `owner_reads` lets them
        read: who buys a unit does not learn who represented the seller."""
        now = self.clock.now()
        since = {unit: self.owners.owner_since(community_id, person, unit, now) for unit in owned}

        def reads(proxy: Proxy) -> bool:
            if proxy.grantee_person == person and proxy.status is ProxyStatus.GRANTED:
                return True
            began = since.get(proxy.unit_id)
            return began is not None and owner_reads(proxy, assembly.status, since=began)

        found = self.proxies.list_for(community_id, assembly.id, person, owned)
        return self._named(community_id, [proxy for proxy in found if reads(proxy)])

    def _named_by_owner(
        self, community_id: CommunityId, unit_id: UnitId, holder: UUID | HolderCode, at: datetime
    ) -> UUID:
        """The resident named by their code or, when they are someone of the unit, whom the owner
        already sees, by id: an id is no way around the code."""
        if not isinstance(holder, UUID):
            person = self._person_with(community_id, holder)
        elif self.people.has_unit_access(community_id, holder, unit_id, at):
            person = holder
        else:
            raise HolderNotFound
        if not self.people.can_hold_proxy(community_id, person, at):
            raise HolderNotFound
        return person

    def _person_with(self, community_id: CommunityId, code: HolderCode) -> UUID:
        person = self.codes.person_with(community_id, _read(code))
        if person is None:
            raise HolderNotFound
        return person

    def _named(self, community_id: CommunityId, proxies: Sequence[Proxy]) -> list[NamedProxy]:
        labels = self.facts.labels(community_id, {proxy.unit_id for proxy in proxies})
        persons = {p for proxy in proxies for p in (proxy.grantor_person, proxy.grantee_person)}
        names = self.facts.names(community_id, persons)
        return [
            NamedProxy(
                proxy,
                *labels[proxy.unit_id],
                grantor_name=names[proxy.grantor_person],
                grantee_name=names[proxy.grantee_person],
            )
            for proxy in proxies
        ]

    def _assembly_shared(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly:
        assembly = self.assemblies.get_shared(community_id, assembly_id)
        if assembly is None:
            raise AssemblyNotFound("Assembly not found")
        return assembly


__all__ = [
    "HolderNotFound",
    "NamedProxy",
    "NotAnOwner",
    "NotYourProxy",
    "Proxies",
    "ProxyNotFound",
    "ProxyRefused",
]
