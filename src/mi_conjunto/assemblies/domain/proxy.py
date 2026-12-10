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
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import DomainError

ProxyId = NewType("ProxyId", UUID)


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


class ProxyRefused(DomainError):
    """A rule stops this proxy from being granted or revoked."""


class ProxiesClosed(ProxyRefused):
    def __init__(self) -> None:
        super().__init__("Proxies are granted and revoked only until the assembly opens")


class SelfProxy(ProxyRefused):
    def __init__(self) -> None:
        super().__init__("An owner cannot name themselves as their own proxy holder")


class UnitAlreadyRepresented(ProxyRefused):
    def __init__(self) -> None:
        super().__init__("This unit already has a proxy granted for this assembly")


class ProxyLimitReached(ProxyRefused):
    def __init__(self, limit: int) -> None:
        super().__init__(
            f"This person already holds {limit} proxies, the most the community allows"
        )
        self.limit = limit


class ProxyNotGranted(ProxyRefused):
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
