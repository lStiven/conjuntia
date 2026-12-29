"""What whoever convenes reads to run an assembly: whether it can open, the quorum while people
arrive, the present units that may not vote and the units to register by hand.

Information only: opening the assembly and opening a question measure again for themselves.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from decimal import Decimal

from mi_conjunto.assemblies.application.ports import (
    AssemblyNotFound,
    AssemblyRepository,
    AttendanceRepository,
    Census,
    Rules,
    UnitNames,
)
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId, AssemblyStatus
from mi_conjunto.assemblies.domain.opening import NotConvened, OpeningCheck, check_opening
from mi_conjunto.assemblies.domain.question import QUORUM, AssemblyNotOpen
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import Clock


@dataclass(frozen=True, slots=True)
class LiveQuorum:
    present_coefficient: Decimal
    total_coefficient: Decimal
    reached: bool
    units_present: int
    units_total: int
    units_not_voting: int  # of the present ones


@dataclass(frozen=True, slots=True)
class NamedUnit:
    unit_id: UnitId
    tower: str
    number: str


@dataclass(frozen=True, slots=True)
class ConvenerView:
    assemblies: AssemblyRepository
    attendances: AttendanceRepository
    names: UnitNames
    census: Census
    rules: Rules
    clock: Clock

    def opening_check(self, community_id: CommunityId, assembly_id: AssemblyId) -> OpeningCheck:
        """Raises `AssemblyNotFound` or `NotConvened`."""
        assembly = self._assembly(community_id, assembly_id)
        if assembly.status is not AssemblyStatus.CONVENED:
            raise NotConvened
        return check_opening(
            scheduled_at=assembly.scheduled_at,
            now=self.clock.now(),
            rules=self.rules(community_id),
            coefficients=self.census.coefficients(community_id),
        )

    def quorum(self, community_id: CommunityId, assembly_id: AssemblyId) -> LiveQuorum:
        """Raises `AssemblyNotFound` or `AssemblyNotOpen` (it never opened)."""
        assembly = self._opened(community_id, assembly_id)
        total, units_total = assembly.coefficient_total, assembly.units_confirmed
        assert total is not None and units_total is not None  # written when it opened
        units = self.attendances.present(community_id, assembly_id)
        present = sum((unit.coefficient for unit in units), Decimal(0))
        return LiveQuorum(
            present_coefficient=present,
            total_coefficient=total,
            reached=QUORUM.reached(present, total),
            units_present=len(units),
            units_total=units_total,
            units_not_voting=sum(not unit.may_vote for unit in units),
        )

    def not_voting(self, community_id: CommunityId, assembly_id: AssemblyId) -> list[NamedUnit]:
        """The present units that may not vote, by tower and number. Raises like `quorum`."""
        self._opened(community_id, assembly_id)
        units = self.attendances.present(community_id, assembly_id)
        return self._named(community_id, {unit.unit_id for unit in units if not unit.may_vote})

    def units(self, community_id: CommunityId, assembly_id: AssemblyId) -> list[NamedUnit]:
        """The community's units until the assembly opens, the ones it copied afterwards, by
        tower and number. Raises `AssemblyNotFound`."""
        assembly = self._assembly(community_id, assembly_id)
        named = self._named(community_id)
        if assembly.opened_at is None:
            return named
        copied = self.names.copied(community_id, assembly_id, [unit.unit_id for unit in named])
        return [unit for unit in named if unit.unit_id in copied]

    def _named(
        self, community_id: CommunityId, only: Collection[UnitId] | None = None
    ) -> list[NamedUnit]:
        return [
            NamedUnit(unit, tower, number)
            for unit, (tower, number) in self.names.community_labels(community_id).items()
            if only is None or unit in only
        ]

    def _opened(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly:
        assembly = self._assembly(community_id, assembly_id)
        if assembly.status not in (AssemblyStatus.OPEN, AssemblyStatus.CLOSED):
            raise AssemblyNotOpen
        return assembly

    def _assembly(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly:
        assembly = self.assemblies.get(community_id, assembly_id)
        if assembly is None:
            raise AssemblyNotFound("Assembly not found")
        return assembly
