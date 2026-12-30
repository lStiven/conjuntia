"""What the assemblies use cases need from outside: ports, and the errors they add."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId
from mi_conjunto.assemblies.domain.attendance import Attendance
from mi_conjunto.assemblies.domain.minutes import StoredMinutes
from mi_conjunto.assemblies.domain.opening import UnitCopy
from mi_conjunto.assemblies.domain.proxy import Proxy, ProxyId, ProxyStatus
from mi_conjunto.assemblies.domain.question import Question, QuestionId
from mi_conjunto.assemblies.domain.refusal import AssemblyReason, Refusal
from mi_conjunto.assemblies.domain.result import OptionTotal
from mi_conjunto.assemblies.domain.vote import UnitStanding, VoteOption
from mi_conjunto.communities.api import CommunityId, CommunityRules, UnitId
from mi_conjunto.shared.api import DomainError


class AssemblyNotFound(DomainError):
    """No such assembly in this community."""


class NoRecipients(Refusal):
    reason = AssemblyReason.NO_RECIPIENTS

    def __init__(self) -> None:
        super().__init__("The community has no owners to send the notice to")


class HolderBusy(Refusal):
    """Another change that counts what the holder has is in progress: try again."""

    reason = AssemblyReason.PERSON_BUSY

    def __init__(self) -> None:
        super().__init__("Another change involving this person is in progress")


class UnitInUse(Refusal):
    """Another change to the unit, such as its owners, is in progress: try again."""

    reason = AssemblyReason.UNIT_BUSY

    def __init__(self) -> None:
        super().__init__("Another change to this unit is in progress")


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

    def list(
        self, community_id: CommunityId, limit: int, only: Collection[AssemblyId] | None = None
    ) -> Sequence[Assembly]:
        """Newest meeting first; `only` limits it to those, before the limit counts."""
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

    def list(self, community_id: CommunityId, assembly_id: AssemblyId) -> Sequence[Proxy]:
        """Every proxy of the assembly, oldest first."""
        ...

    def list_for(
        self,
        community_id: CommunityId,
        assembly_id: AssemblyId,
        person: UUID,
        owned: Collection[UnitId],
    ) -> Sequence[Proxy]:
        """Only those of the units `owned`, in any state, and those `person` holds granted."""
        ...

    def granted_to(
        self, community_id: CommunityId, person: UUID, assembly_id: AssemblyId | None = None
    ) -> Sequence[Proxy]:
        """The granted proxies `person` holds, of one assembly or of all."""
        ...

    def void_granted_by(
        self, community_id: CommunityId, person: UUID, unit_id: UnitId, at: datetime
    ) -> int:
        """Voids what the person granted for the unit at assemblies that are not closed or
        cancelled yet; the number voided."""
        ...


class ProxyCodeRepository(Protocol):
    """A code serves once, and until an assembly of the community opens after it was made: a
    spent or ended one is read as if it did not exist."""

    def code_of(self, community_id: CommunityId, person_id: UUID) -> str | None: ...

    def person_with(self, community_id: CommunityId, code: str) -> UUID | None: ...

    def spend(self, community_id: CommunityId, person_id: UUID, code: str, *, at: datetime) -> bool:
        """One conditional update. `False` when it is no longer that person's code or no longer
        serves: of two simultaneous uses, one wins."""
        ...

    def save(self, community_id: CommunityId, person_id: UUID, code: str, *, at: datetime) -> bool:
        """The person's only code from now on. `False` when someone else of the community has
        it: nothing is written then."""
        ...


class QuestionNotFound(DomainError):
    """No such question in this community."""


class QuestionRepository(Protocol):
    def add(self, question: Question) -> Question:
        """Writes it at the next position of its assembly (the positions are given out one at a
        time) and returns it with that position."""
        ...

    def get(self, community_id: CommunityId, question_id: QuestionId) -> Question | None: ...

    def list(self, community_id: CommunityId, assembly_id: AssemblyId) -> Sequence[Question]:
        """In position order."""
        ...

    def present_coefficient(self, community_id: CommunityId, assembly_id: AssemblyId) -> Decimal:
        """The coefficients, as copied when the assembly opened, of the units that registered
        their attendance: each unit once."""
        ...

    def another_is_open(self, community_id: CommunityId, assembly_id: AssemblyId) -> bool: ...

    def open(self, community_id: CommunityId, question_id: QuestionId, *, at: datetime) -> bool:
        """One conditional update, `draft` to `open`. `False` when it was not a draft, or when
        another question of the assembly is open (the unique index)."""
        ...

    def save_result(
        self, community_id: CommunityId, question_id: QuestionId, result: dict[str, object]
    ) -> None:
        """Writes the official result of a question that has closed, once."""
        ...

    def close(self, community_id: CommunityId, question_id: QuestionId, *, at: datetime) -> bool:
        """One conditional update, `open` to `closed`: it waits for the votes in flight (they
        hold a share lock on the question) and later votes find it closed."""
        ...


class AssemblyClosings(Protocol):
    def claim(self, community_id: CommunityId, assembly_id: AssemblyId, *, at: datetime) -> bool:
        """One conditional update: `open` becomes `closed`. `False` when it was not open."""
        ...

    def cancel(self, community_id: CommunityId, assembly_id: AssemblyId) -> bool:
        """One conditional update: `convened` becomes `cancelled`. `False` otherwise."""
        ...


class VoteRepository(Protocol):
    def counted(
        self, community_id: CommunityId, question: Question
    ) -> tuple[dict[VoteOption, OptionTotal], int, int]:
        """The votes added up per option and weighted by the copied coefficient, how many units
        participated and how many votes or participations are stored."""
        ...

    def votes_of(
        self, community_id: CommunityId, question: Question, units: Collection[UnitId] | None
    ) -> list[tuple[UnitId, VoteOption | None]]:
        """The units that voted and, on an open ballot, their option; `units` limits it. An
        option is never given for a secret ballot."""
        ...

    def cast(
        self,
        community_id: CommunityId,
        question: Question,
        unit_id: UnitId,
        representative: UUID,
        option: VoteOption,
    ) -> bool:
        """The vote, in one insert that only writes if the question is open and the unit was
        copied, may vote and is present. `False` when nothing was written. A secret ballot also
        counts it in the tally, in the same transaction."""
        ...

    def earlier_option(
        self, community_id: CommunityId, question_id: QuestionId, unit_id: UnitId
    ) -> VoteOption | None:
        """The option of the unit's open-ballot vote, if it has one."""
        ...

    def has_participated(
        self, community_id: CommunityId, question_id: QuestionId, unit_id: UnitId
    ) -> bool:
        """Whether the unit already voted on a secret ballot."""
        ...

    def standing(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_id: UnitId
    ) -> UnitStanding: ...


class People(Protocol):
    def lock(self, community_id: CommunityId, person_id: UUID) -> bool:
        """Locks the person's row until the transaction ends; `False` if there is no such
        person. Raises `HolderBusy` when another transaction does not release it in time."""
        ...

    def can_hold_proxy(self, community_id: CommunityId, person_id: UUID, at: datetime) -> bool:
        """A resident with an account: someone who can enter the app and act."""
        ...

    def has_unit_access(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> bool:
        """Any relation in force with that unit."""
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

    def of_units(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, Attendance]:
        """The attendance of each of those units that has one."""
        ...

    def list(self, community_id: CommunityId, assembly_id: AssemblyId) -> Sequence[Attendance]:
        """In arrival order."""
        ...

    def present(self, community_id: CommunityId, assembly_id: AssemblyId) -> Sequence[UnitCopy]:
        """What the opening copied of each unit that registered its attendance: each unit once."""
        ...


class Owners(Protocol):
    def lock(self, community_id: CommunityId, unit_id: UnitId) -> bool:
        """Nobody becomes or stops being an owner of the unit until the transaction ends;
        `False` if there is no such unit. Raises `UnitInUse` when another transaction does not
        release it in time."""
        ...

    def is_owner(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> bool: ...

    def owner_since(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> datetime | None:
        """When an owner of the unit began to be one; `None` if they are not."""
        ...

    def unit_has_owner(self, community_id: CommunityId, unit_id: UnitId, at: datetime) -> bool: ...


class UnitsOfAssembly(Protocol):
    def has(self, community_id: CommunityId, assembly_id: AssemblyId, unit_id: UnitId) -> bool:
        """Whether the unit was copied when the assembly opened (it exists in the community)."""
        ...


class UnitFacts(Protocol):
    """What a person reads about the units they stand for."""

    def labels(
        self, community_id: CommunityId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, tuple[str, str]]:
        """The tower and number of each unit."""
        ...

    def names(self, community_id: CommunityId, person_ids: Collection[UUID]) -> dict[UUID, str]: ...

    def current_coefficients(
        self, community_id: CommunityId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, Decimal]: ...

    def copied(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, UnitCopy]:
        """What the opening copied of those units; one loaded later is absent."""
        ...


class UnitNames(Protocol):
    """The units whoever convenes names on a screen."""

    def community_labels(self, community_id: CommunityId) -> dict[UnitId, tuple[str, str]]:
        """The tower and number of every unit of the community, in that order."""
        ...

    def copied(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, UnitCopy]:
        """What the opening copied of those units; one loaded later is absent."""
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


class MinutesRepository(Protocol):
    def add(self, minutes: StoredMinutes) -> bool:
        """Writes the minutes unless the assembly already has them (`False`)."""
        ...

    def get(self, community_id: CommunityId, assembly_id: AssemblyId) -> StoredMinutes | None: ...

    def exists(self, community_id: CommunityId, assembly_id: AssemblyId) -> bool: ...


class MinutesQueue(Protocol):
    def enqueue(self, community_id: CommunityId, assembly_id: AssemblyId, *, now: datetime) -> None:
        """Queues the job that writes the minutes, in the caller's transaction."""
        ...


class MinutesSources(Protocol):
    """What the minutes show that the assembly's own tables do not hold."""

    def coefficients(
        self, community_id: CommunityId, assembly_id: AssemblyId
    ) -> dict[UnitId, Decimal]:
        """The coefficient copied for each unit when the assembly opened."""
        ...

    def labels(
        self, community_id: CommunityId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, str]: ...

    def community_name(self, community_id: CommunityId) -> str: ...
