"""Proxies of an assembly (M11.3). Pure: no clock, no I/O.

An owner names another resident to stand for their unit at one assembly. It is granted and
revoked only until the assembly opens, and it is valid for that assembly alone. A unit has at
most one proxy granted at a time, and a person holds at most the community's
`max_proxies_per_person` granted ones for the same assembly.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import NewType
from uuid import UUID

from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyStatus
from mi_conjunto.assemblies.domain.refusal import AssemblyReason, Refusal
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import DomainError

ProxyId = NewType("ProxyId", UUID)
# What an owner typed to name a holder: still to be read and looked up. Never logged.
HolderCode = NewType("HolderCode", str)


class ProxyStatus(StrEnum):
    GRANTED = "granted"
    REVOKED = "revoked"  # the owner took it back before the assembly opened
    VOID = "void"  # the grantor stopped being the unit's owner


@dataclass(frozen=True, slots=True)
class Proxy:
    id: ProxyId
    community_id: CommunityId
    assembly_id: UUID
    unit_id: UnitId
    grantor_person: UUID
    grantee_person: UUID
    status: ProxyStatus
    granted_at: datetime
    granted_by: UUID  # the account that made the request
    ended_at: datetime | None = None
    ended_by: UUID | None = None


class SelfProxy(DomainError):
    """The holder named is the owner: wrong input, not a refusal."""

    def __init__(self) -> None:
        super().__init__("An owner cannot name themselves as their own proxy holder")


class ProxyRefused(Refusal):
    """A rule stops this proxy from being granted or revoked."""


class ProxiesClosed(ProxyRefused):
    reason = AssemblyReason.PROXIES_CLOSED

    def __init__(self) -> None:
        super().__init__("Proxies are granted and revoked only until the assembly opens")


class UnitAlreadyRepresented(ProxyRefused):
    reason = AssemblyReason.UNIT_ALREADY_REPRESENTED

    def __init__(self) -> None:
        super().__init__("This unit already has a proxy granted for this assembly")


class ProxyLimitReached(ProxyRefused):
    reason = AssemblyReason.PROXY_LIMIT_REACHED

    def __init__(self, limit: int) -> None:
        super().__init__(
            f"This person already holds {limit} proxies, the most the community allows"
        )
        self.limit = limit


class ProxyNotGranted(ProxyRefused):
    reason = AssemblyReason.PROXY_NOT_GRANTED

    def __init__(self) -> None:
        super().__init__("The proxy is no longer granted")


def check_can_change(assembly: Assembly) -> None:
    """Granting or revoking is open only while the assembly waits to open."""
    if assembly.status is not AssemblyStatus.CONVENED:
        raise ProxiesClosed


def check_grant(*, grantor: UUID, grantee: UUID, held_by_grantee: int, limit: int) -> None:
    """The person-level rules of a grant. `held_by_grantee`: proxies the grantee already holds
    granted for this assembly, counted under the lock of their row."""
    if grantor == grantee:
        raise SelfProxy
    if held_by_grantee >= limit:
        raise ProxyLimitReached(limit)


def owner_reads(proxy: Proxy, assembly: AssemblyStatus, *, since: datetime) -> bool:
    """Whether someone who owns the proxy's unit from `since` reads it: the ones granted from then
    on and, whenever it was granted, the one that stands for the unit now. A proxy stays `granted`
    once its assembly ends, so the state alone does not say that it is in force."""
    in_force = proxy.status is ProxyStatus.GRANTED and assembly in (
        AssemblyStatus.CONVENED,
        AssemblyStatus.OPEN,
    )
    return in_force or proxy.granted_at >= since
