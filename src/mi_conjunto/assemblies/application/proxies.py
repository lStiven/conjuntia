"""Granting and revoking proxies (M11.3).

A grant takes a share lock on the assembly row (an opening waits for it, so a proxy is always
ordered before the opening or refused after it) and then the lock of the grantee's person row,
counts what they hold and writes. The partial unique index on `(assembly, unit)` where granted
is the backstop for two simultaneous grants of one unit.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from uuid import UUID, uuid4

from mi_conjunto.assemblies.application.ports import (
    AssemblyNotFound,
    AssemblyRepository,
    Owners,
    People,
    ProxyRepository,
    Rules,
)
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId
from mi_conjunto.assemblies.domain.proxy import (
    Proxy,
    ProxyId,
    ProxyNotGranted,
    ProxyRefused,
    ProxyStatus,
    UnitAlreadyRepresented,
    check_can_change,
    check_grant,
)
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


class GranteeNotFound(DomainError):
    """The person named is not a resident of this community with an account."""


class ProxyNotFound(DomainError):
    """No such proxy in this community."""


@dataclass(frozen=True, slots=True)
class Granted:
    proxy: Proxy


class Proxies:
    def __init__(
        self,
        assemblies: AssemblyRepository,
        proxies: ProxyRepository,
        owners: Owners,
        people: People,
        rules: Rules,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._assemblies = assemblies
        self._proxies = proxies
        self._owners = owners
        self._people = people
        self._rules = rules
        self._clock = clock
        self._new_id = new_id

    def grant(
        self,
        community_id: CommunityId,
        assembly_id: AssemblyId,
        *,
        unit_id: UnitId,
        grantor_person: UUID,
        grantee_person: UUID,
        by_account: UUID,
    ) -> Granted:
        """An owner names a resident to stand for their unit. Raises `AssemblyNotFound`,
        `ProxyRefused`, `SelfProxy`, `NotAnOwner`, `GranteeNotFound` or `HolderBusy`; nothing is
        written then."""
        assembly = self._assembly_shared(community_id, assembly_id)
        check_can_change(assembly)
        now = self._clock.now()
        if not self._owners.is_owner(community_id, grantor_person, unit_id, now):
            raise NotAnOwner
        if not self._people.can_hold_proxy(community_id, grantee_person, now):
            raise GranteeNotFound("The proxy holder must be a resident with an account")
        # The count and the write of one grantee's proxies run one at a time.
        if not self._people.lock(community_id, grantee_person):
            raise GranteeNotFound("The proxy holder must be a resident with an account")
        held = self._proxies.count_granted_to(community_id, assembly_id, grantee_person)
        check_grant(
            grantor=grantor_person,
            grantee=grantee_person,
            held_by_grantee=held,
            limit=self._rules(community_id).max_proxies_per_person,
        )
        proxy = Proxy(
            id=ProxyId(self._new_id()),
            community_id=community_id,
            assembly_id=assembly_id,
            unit_id=unit_id,
            grantor_person=grantor_person,
            grantee_person=grantee_person,
            status=ProxyStatus.GRANTED,
            granted_at=now,
            granted_by=by_account,
        )
        if not self._proxies.add(proxy):
            raise UnitAlreadyRepresented
        return Granted(proxy)

    def revoke(
        self,
        community_id: CommunityId,
        assembly_id: AssemblyId,
        proxy_id: ProxyId,
        *,
        by_person: UUID,
        by_account: UUID,
    ) -> Proxy:
        """The grantor or an owner of the unit takes it back, before the assembly opens."""
        assembly = self._assembly_shared(community_id, assembly_id)
        proxy = self._proxies.get(community_id, proxy_id)
        if proxy is None or proxy.assembly_id != assembly_id:
            raise ProxyNotFound("Proxy not found")
        now = self._clock.now()
        if by_person != proxy.grantor_person and not self._owners.is_owner(
            community_id, by_person, proxy.unit_id, now
        ):
            raise NotYourProxy
        check_can_change(assembly)
        if not self._proxies.end(
            community_id, proxy_id, status=ProxyStatus.REVOKED, at=now, by=by_account
        ):
            raise ProxyNotGranted
        ended = self._proxies.get(community_id, proxy_id)
        assert ended is not None  # it was just read in this transaction
        return ended

    def list(
        self, community_id: CommunityId, assembly_id: AssemblyId, person: UUID | None
    ) -> Sequence[Proxy]:
        """The assembly's proxies; `person` limits them to those they granted or hold."""
        if self._assemblies.get(community_id, assembly_id) is None:
            raise AssemblyNotFound("Assembly not found")
        return self._proxies.list(community_id, assembly_id, person)

    def _assembly_shared(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly:
        assembly = self._assemblies.get_shared(community_id, assembly_id)
        if assembly is None:
            raise AssemblyNotFound("Assembly not found")
        return assembly


__all__ = [
    "Granted",
    "GranteeNotFound",
    "NotAnOwner",
    "NotYourProxy",
    "Proxies",
    "ProxyNotFound",
    "ProxyRefused",
]
