"""What the assemblies use cases need from outside: ports, and the errors they add."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId
from mi_conjunto.assemblies.domain.attendance import Attendance
from mi_conjunto.assemblies.domain.opening import UnitCopy
from mi_conjunto.assemblies.domain.proxy import Proxy, ProxyId, ProxyStatus
from mi_conjunto.communities.api import CommunityId, CommunityRules, UnitId
from mi_conjunto.shared.api import DomainError


class AssemblyNotFound(DomainError):
    """No such assembly in this community."""


class NoRecipients(DomainError):
    """The community has no owner to send the notice to."""


class AssemblyRepository(Protocol):
    def add(self, assembly: Assembly) -> bool:
        """`False` when the community already has an assembly with this idempotency key (a
        simultaneous request won): nothing is written then."""
        ...

    def by_key(self, community_id: CommunityId, key: str) -> Assembly | None: ...

    def get(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly | None: ...

    def get_shared(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly | None:
        """Like `get`, holding a share lock on the row until the transaction ends: an opening
        (a conditional update of its status) waits for it, so what is written next is ordered
        before the opening."""
        ...

    def list(self, community_id: CommunityId, limit: int) -> Sequence[Assembly]:
        """Newest meeting first."""
        ...


class ProxyRepository(Protocol):
    def add(self, proxy: Proxy) -> bool:
        """`False` when the unit already has a proxy granted for this assembly (a simultaneous
        request won): nothing is written then."""
        ...

    def get(self, community_id: CommunityId, proxy_id: ProxyId) -> Proxy | None: ...

    def count_granted_to(
        self, community_id: CommunityId, assembly_id: AssemblyId, grantee: UUID
    ) -> int: ...

    def end(
        self,
        community_id: CommunityId,
        proxy_id: ProxyId,
        *,
        status: ProxyStatus,
        at: datetime,
        by: UUID | None,
    ) -> bool:
        """One conditional update, `granted` to `revoked` or `void`. `False` when it was no
        longer granted."""
        ...

    def granted_for_unit(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_id: UnitId
    ) -> Proxy | None: ...

    def list(
        self, community_id: CommunityId, assembly_id: AssemblyId, person: UUID | None
    ) -> Sequence[Proxy]:
        """Every proxy of the assembly, or only those `person` granted or holds. Oldest first."""
        ...

    def void_granted_by(
        self, community_id: CommunityId, person: UUID, unit_id: UnitId, at: datetime
    ) -> int:
        """Voids what the person granted for the unit at assemblies that are not closed or
        cancelled yet; the number voided."""
        ...


class People(Protocol):
    def lock(self, community_id: CommunityId, person_id: UUID) -> bool:
        """Locks the person's row until the transaction ends; `False` if there is no such person."""
        ...

    def can_hold_proxy(self, community_id: CommunityId, person_id: UUID, at: datetime) -> bool:
        """A resident with an account: someone who can enter the app and act."""
        ...


class AssemblyOpenings(Protocol):
    def claim(
        self,
        community_id: CommunityId,
        assembly_id: AssemblyId,
        *,
        at: datetime,
        rules: dict[str, object],
        units_confirmed: int,
        coefficient_total: Decimal,
        attendance_seed: bytes,
    ) -> bool:
        """One conditional update: `convened` becomes `open`. `False` when it was not
        `convened` (two simultaneous openings have one winner)."""
        ...

    def copy_units(
        self, community_id: CommunityId, assembly_id: AssemblyId, units: Sequence[UnitCopy]
    ) -> None:
        """Insert-only: the copies are never changed."""
        ...


class AttendanceRepository(Protocol):
    def add(self, attendance: Attendance) -> Attendance | None:
        """Insert-only. `None` when the unit already has an attendance in this assembly (a
        unit counts once, however many owners arrive): the caller reads the existing one."""
        ...

    def of_unit(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_id: UnitId
    ) -> Attendance | None: ...

    def list(self, community_id: CommunityId, assembly_id: AssemblyId) -> Sequence[Attendance]:
        """In arrival order."""
        ...


class Owners(Protocol):
    def is_owner(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> bool: ...

    def unit_has_owner(self, community_id: CommunityId, unit_id: UnitId, at: datetime) -> bool: ...


class UnitsOfAssembly(Protocol):
    def has(self, community_id: CommunityId, assembly_id: AssemblyId, unit_id: UnitId) -> bool:
        """Whether the unit was copied when the assembly opened (it exists in the community)."""
        ...


class Census(Protocol):
    def coefficients(self, community_id: CommunityId) -> dict[UnitId, Decimal]: ...

    def in_good_standing(
        self, community_id: CommunityId, unit_ids: Collection[UnitId], at: datetime
    ) -> frozenset[UnitId]: ...


class Rules(Protocol):
    def __call__(self, community_id: CommunityId) -> CommunityRules: ...


class Notices(Protocol):
    def audience(self, community_id: CommunityId, at: datetime) -> list[UUID]:
        """The persons the notice goes to, in unit order."""
        ...

    def send(
        self, community_id: CommunityId, recipients: Sequence[UUID], subject: str, body: str
    ) -> None:
        """Queue one email per recipient, in the caller's transaction."""
        ...
