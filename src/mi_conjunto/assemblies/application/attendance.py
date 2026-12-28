"""Registering attendance (M11.2).

A unit counts once, however many of its owners arrive and however it was registered: the
insert is `ON CONFLICT DO NOTHING` on `(assembly, unit)`, and the one that lost is answered with
the row that won. An attendance is never edited.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from uuid import UUID, uuid4

from mi_conjunto.assemblies.application.ports import (
    AssemblyNotFound,
    AssemblyRepository,
    AttendanceRepository,
    Owners,
    ProxyRepository,
    UnitsOfAssembly,
)
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId
from mi_conjunto.assemblies.domain.attendance import (
    Attendance,
    AttendanceId,
    AttendanceRefused,
    Code,
    InvalidCode,
    Method,
    NotOpen,
    UnitWithoutOwner,
    check_can_register,
    code_is_valid,
    current_code,
)
from mi_conjunto.assemblies.domain.refusal import AssemblyReason, Refusal
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import Clock, DomainError


class UnitNotInAssembly(DomainError):
    """The unit is not one of this community's."""


class NotTheOwner(Refusal):
    """Only an owner of the unit, or its proxy holder, registers it with the code."""

    reason = AssemblyReason.NOT_YOUR_UNIT

    def __init__(self) -> None:
        super().__init__("Only an owner of the unit or its proxy holder registers it")


@dataclass(frozen=True, slots=True)
class Registered:
    attendance: Attendance
    created: bool  # False: the unit was already registered; this is the earlier entry


class Attendances:
    def __init__(
        self,
        assemblies: AssemblyRepository,
        attendances: AttendanceRepository,
        owners: Owners,
        proxies: ProxyRepository,
        units: UnitsOfAssembly,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._assemblies = assemblies
        self._attendances = attendances
        self._owners = owners
        self._proxies = proxies
        self._units = units
        self._clock = clock
        self._new_id = new_id

    def code(self, community_id: CommunityId, assembly_id: AssemblyId) -> Code:
        """The code the room's screen shows now. Raises `NotOpen`."""
        assembly = self._assembly(community_id, assembly_id)
        check_can_register(assembly, self._clock.now())
        return current_code(self._seed(assembly), assembly_id, self._clock.now())

    def scan(
        self,
        community_id: CommunityId,
        assembly_id: AssemblyId,
        *,
        person_id: UUID,
        account_id: UUID,
        unit_id: UnitId,
        code: str,
    ) -> Registered:
        """An owner, or the holder of the unit's granted proxy, registers it with the code on
        the screen (the entry then names who is represented). Raises
        `AssemblyNotFound`, `NotOpen`, `EntryClosed`, `InvalidCode`, `NotTheOwner` or
        `UnitNotInAssembly`; nothing is written then."""
        assembly = self._assembly(community_id, assembly_id)
        now = self._clock.now()
        check_can_register(assembly, now)
        represented: UUID | None = None
        if not self._owners.is_owner(community_id, person_id, unit_id, now):
            proxy = self._proxies.granted_for_unit(community_id, assembly_id, unit_id)
            if (
                proxy is None
                or proxy.grantee_person != person_id
                # A proxy stops counting when its grantor stops owning the unit, even before
                # the reaction that voids it has run.
                or not self._owners.is_owner(community_id, proxy.grantor_person, unit_id, now)
            ):
                raise NotTheOwner
            represented = proxy.grantor_person
        if not code_is_valid(self._seed(assembly), assembly_id, code, now):
            raise InvalidCode
        return self._register(
            community_id, assembly_id, unit_id, Method.QR, person_id, account_id, represented
        )

    def manual(
        self,
        community_id: CommunityId,
        assembly_id: AssemblyId,
        *,
        unit_id: UnitId,
        account_id: UUID,
    ) -> Registered:
        """The administrator registers a unit whose owner is in the room (no phone, no
        account). The entry says it was manual and who made it."""
        assembly = self._assembly(community_id, assembly_id)
        now = self._clock.now()
        check_can_register(assembly, now)
        if not self._units.has(community_id, assembly_id, unit_id):
            raise UnitNotInAssembly("Unit not found")
        if not self._owners.unit_has_owner(community_id, unit_id, now):
            raise UnitWithoutOwner
        return self._register(community_id, assembly_id, unit_id, Method.MANUAL, None, account_id)

    def list(self, community_id: CommunityId, assembly_id: AssemblyId) -> Sequence[Attendance]:
        self._assembly(community_id, assembly_id)
        return self._attendances.list(community_id, assembly_id)

    def _register(
        self,
        community_id: CommunityId,
        assembly_id: AssemblyId,
        unit_id: UnitId,
        method: Method,
        person_id: UUID | None,
        account_id: UUID,
        represented: UUID | None = None,
    ) -> Registered:
        if not self._units.has(community_id, assembly_id, unit_id):
            raise UnitNotInAssembly("Unit not found")
        attendance = Attendance(
            id=AttendanceId(self._new_id()),
            community_id=community_id,
            assembly_id=assembly_id,
            unit_id=unit_id,
            method=method,
            person_id=person_id,
            representing_person_id=represented,
            registered_by=account_id,
            arrived_at=self._clock.now(),
        )
        created = self._attendances.add(attendance)
        if created is not None:
            return Registered(created, created=True)
        earlier = self._attendances.of_unit(community_id, assembly_id, unit_id)
        assert earlier is not None  # the conflict is on this very unit
        return Registered(earlier, created=False)

    def _assembly(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly:
        # A share lock: closing the assembly (a conditional update) waits for registrations in
        # flight, and a later one finds it closed, so the minutes see every attendance.
        assembly = self._assemblies.get_shared(community_id, assembly_id)
        if assembly is None:
            raise AssemblyNotFound("Assembly not found")
        return assembly

    @staticmethod
    def _seed(assembly: Assembly) -> bytes:
        if assembly.attendance_seed is None:
            raise NotOpen
        return assembly.attendance_seed


__all__ = ["AttendanceRefused", "Attendances", "NotTheOwner", "Registered", "UnitNotInAssembly"]
