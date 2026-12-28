"""What the minutes of an assembly say (M11.6). Pure: no clock, no I/O, no PDF.

The record is assembled from what the assembly already stored: the copy taken when it opened,
the attendance, and each question's official result. Nothing here is recomputed from live data,
so the minutes of a closed assembly never change.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import NewType
from uuid import UUID

from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.assemblies.domain.attendance import Method
from mi_conjunto.assemblies.domain.question import Ballot, Majority
from mi_conjunto.assemblies.domain.refusal import AssemblyReason, Refusal
from mi_conjunto.assemblies.domain.result import Result
from mi_conjunto.communities.api import CommunityId

MinutesId = NewType("MinutesId", UUID)


class AssemblyNotClosed(Refusal):
    reason = AssemblyReason.ASSEMBLY_NOT_CLOSED

    def __init__(self) -> None:
        super().__init__("The minutes are written once the assembly has closed")


@dataclass(frozen=True, slots=True)
class AttendanceLine:
    unit: str
    coefficient: Decimal
    arrived_at: datetime
    method: Method
    by_proxy: bool


@dataclass(frozen=True, slots=True)
class QuestionLine:
    position: int
    text: str
    majority: Majority
    ballot: Ballot
    opened_at: datetime
    closed_at: datetime
    quorum_coefficient: Decimal
    result: Result
    unit_votes: tuple[tuple[str, str], ...]  # (unit, option); empty on a secret ballot


@dataclass(frozen=True, slots=True)
class MinutesData:
    community: str
    title: str
    location: str | None
    scheduled_at: datetime
    opened_at: datetime
    closed_at: datetime
    units_total: int
    coefficient_total: Decimal
    attendance: tuple[AttendanceLine, ...]
    questions: tuple[QuestionLine, ...]
    generated_at: datetime

    @property
    def present_coefficient(self) -> Decimal:
        return sum((line.coefficient for line in self.attendance), Decimal(0))


@dataclass(frozen=True, slots=True)
class StoredMinutes:
    id: MinutesId
    community_id: CommunityId
    assembly_id: AssemblyId
    content: bytes
    sha256: str
    generated_at: datetime
