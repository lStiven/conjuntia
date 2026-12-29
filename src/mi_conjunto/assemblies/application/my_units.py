"""The units a person stands for in one assembly: the ones they own and the ones whose proxy they
hold, each with its coefficient, whether it may vote and its attendance."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from mi_conjunto.assemblies.application.ports import AttendanceRepository, UnitFacts
from mi_conjunto.assemblies.application.reading import Reader, Reading
from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.assemblies.domain.attendance import Attendance
from mi_conjunto.communities.api import CommunityId, UnitId


class StandsAs(StrEnum):
    OWNER = "owner"
    PROXY = "proxy"


@dataclass(frozen=True, slots=True)
class MyUnit:
    unit_id: UnitId
    tower: str
    number: str
    relation: StandsAs
    grantor_name: str | None  # only for a proxy: who they stand for
    coefficient: Decimal
    may_vote: bool | None  # `None` until the assembly opens: nothing is decided before
    attendance: Attendance | None


@dataclass(frozen=True, slots=True)
class MyUnits:
    reading: Reading
    attendances: AttendanceRepository
    facts: UnitFacts

    def __call__(
        self, community_id: CommunityId, assembly_id: AssemblyId, reader: Reader
    ) -> list[MyUnit]:
        """Their own units first, then by tower and number. Raises `MayNotRead` or
        `AssemblyNotFound`."""
        assembly = self.reading.assembly(community_id, assembly_id, reader)
        # An owner whose co-owner named them stands for the unit as its owner.
        grantors = {
            proxy.unit_id: proxy.grantor_person
            for proxy in self.reading.held(community_id, reader, assembly_id)
            if proxy.unit_id not in reader.owned
        }
        units = reader.owned | grantors.keys()
        if not units:
            return []
        terms: dict[UnitId, tuple[Decimal, bool | None]]
        if assembly.opened_at is None:
            current = self.facts.current_coefficients(community_id, units)
            terms = {unit: (coefficient, None) for unit, coefficient in current.items()}
        else:  # a unit loaded after the opening was not copied, so it is not in the assembly
            copied = self.facts.copied(community_id, assembly_id, units)
            terms = {unit: (copy.coefficient, copy.may_vote) for unit, copy in copied.items()}
        labels = self.facts.labels(community_id, terms.keys())
        names = self.facts.names(community_id, set(grantors.values()))
        attendances = self.attendances.of_units(community_id, assembly_id, terms.keys())
        rows = [
            MyUnit(
                unit_id=unit,
                tower=labels[unit][0],
                number=labels[unit][1],
                relation=StandsAs.PROXY if unit in grantors else StandsAs.OWNER,
                grantor_name=names.get(grantors[unit]) if unit in grantors else None,
                coefficient=coefficient,
                may_vote=may_vote,
                attendance=attendances.get(unit),
            )
            for unit, (coefficient, may_vote) in terms.items()
        ]
        return sorted(rows, key=lambda row: (row.relation, row.tower, row.number))
