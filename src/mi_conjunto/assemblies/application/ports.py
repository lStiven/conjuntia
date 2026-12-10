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

    def list(self, community_id: CommunityId, limit: int) -> Sequence[Assembly]:
        """Newest meeting first."""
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
