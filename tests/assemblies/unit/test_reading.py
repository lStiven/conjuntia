"""Who reads assemblies, the units a person stands for in one, and the terms it shows (B4 to B6).

The use cases run over fakes that only store rows; every rule is the real code."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import cast
from uuid import UUID, uuid4

import pytest

from mi_conjunto.assemblies.application.my_units import MyUnits
from mi_conjunto.assemblies.application.ports import (
    AssemblyNotFound,
    AssemblyRepository,
    AttendanceRepository,
    Owners,
    ProxyRepository,
)
from mi_conjunto.assemblies.application.reading import MayNotRead, Reader, Reading
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId, AssemblyStatus
from mi_conjunto.assemblies.domain.attendance import Attendance, AttendanceId, Method
from mi_conjunto.assemblies.domain.opening import UnitCopy, rules_snapshot, terms_of
from mi_conjunto.assemblies.domain.proxy import Proxy, ProxyId, ProxyStatus
from mi_conjunto.communities.api import CommunityId, CommunityRules, UnitId
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2027, 1, 20, 15, tzinfo=UTC)
COMMUNITY = CommunityId(uuid4())
ME, NEIGHBOUR = uuid4(), uuid4()
MINE, THEIRS = UnitId(uuid4()), UnitId(uuid4())


@dataclass
class World:
    """What PostgreSQL and the other modules hold, as the ports the use cases ask."""

    assemblies: list[Assembly] = field(default_factory=list)
    proxies: list[Proxy] = field(default_factory=list)
    owners: set[tuple[UUID, UnitId]] = field(default_factory=lambda: {(NEIGHBOUR, THEIRS)})
    copies: list[UnitCopy] = field(default_factory=list)
    attendances: list[Attendance] = field(default_factory=list)
    coefficients: dict[UnitId, Decimal] = field(
        default_factory=lambda: {MINE: Decimal("1.5"), THEIRS: Decimal("2.5")}
    )

    def convened(self, days: int = 0) -> Assembly:
        assembly = Assembly(
            id=AssemblyId(uuid4()),
            community_id=COMMUNITY,
            title="Ordinaria",
            location=None,
            scheduled_at=NOW + timedelta(days=days),
            status=AssemblyStatus.CONVENED,
            convened_by=uuid4(),
            created_at=NOW,
            notice_queued_at=NOW,
            whatsapp_text="",
        )
        self.assemblies.append(assembly)
        return assembly

    def grant(self, assembly: Assembly, unit: UnitId = THEIRS, grantor: UUID = NEIGHBOUR) -> None:
        self.proxies.append(
            Proxy(
                id=ProxyId(uuid4()),
                community_id=COMMUNITY,
                assembly_id=assembly.id,
                unit_id=unit,
                grantor_person=grantor,
                grantee_person=ME,
                status=ProxyStatus.GRANTED,
                granted_at=NOW,
                granted_by=uuid4(),
            )
        )

    # AssemblyRepository
    def get(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly | None:
        return next((a for a in self.assemblies if a.id == assembly_id), None)

    def list(
        self, community_id: CommunityId, limit: int, only: Collection[AssemblyId] | None = None
    ) -> Sequence[Assembly]:
        latest = sorted(self.assemblies, key=lambda a: a.scheduled_at, reverse=True)
        return [a for a in latest if only is None or a.id in only][:limit]

    # ProxyRepository
    def granted_to(
        self, community_id: CommunityId, person: UUID, assembly_id: AssemblyId | None = None
    ) -> Sequence[Proxy]:
        return [
            p
            for p in self.proxies
            if p.grantee_person == person
            and p.status is ProxyStatus.GRANTED
            and assembly_id in (None, p.assembly_id)
        ]

    # Owners
    def is_owner(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> bool:
        return (person_id, unit_id) in self.owners

    # AttendanceRepository
    def of_units(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, Attendance]:
        return {a.unit_id: a for a in self.attendances if a.unit_id in unit_ids}

    # UnitFacts
    def labels(
        self, community_id: CommunityId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, tuple[str, str]]:
        known = {MINE: ("B", "101"), THEIRS: ("A", "202")}
        return {unit: known.get(unit, ("C", "303")) for unit in unit_ids}

    def names(self, community_id: CommunityId, person_ids: Collection[UUID]) -> dict[UUID, str]:
        return {NEIGHBOUR: "Nora Vecina"}

    def current_coefficients(
        self, community_id: CommunityId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, Decimal]:
        return {unit: self.coefficients[unit] for unit in unit_ids}

    def copied(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, UnitCopy]:
        return {copy.unit_id: copy for copy in self.copies if copy.unit_id in unit_ids}

    def reading(self) -> Reading:
        return Reading(
            cast(AssemblyRepository, self),
            cast(ProxyRepository, self),
            cast(Owners, self),
            ManualClock(NOW),
        )

    def my_units(self) -> MyUnits:
        return MyUnits(self.reading(), cast(AttendanceRepository, self), self)


OWNER = Reader(ME, convenes=False, related=True, owned=frozenset({MINE}))
TENANT = Reader(ME, convenes=False, related=True, owned=frozenset())  # or a household member
CONVENER = Reader(uuid4(), convenes=True, related=False, owned=frozenset())
PLATFORM = Reader(None, convenes=True, related=False, owned=frozenset())
GUARD = Reader(uuid4(), convenes=False, related=False, owned=frozenset())


@pytest.mark.parametrize("reader", [OWNER, CONVENER, PLATFORM])
def test_an_owner_and_whoever_convenes_read_every_assembly(reader: Reader) -> None:
    world = World()
    first, second = world.convened(days=1), world.convened(days=2)

    assert world.reading().list(COMMUNITY, reader, 50) == [second, first]
    assert world.reading().assembly(COMMUNITY, first.id, reader) == first


def test_a_holder_who_owns_nothing_reads_only_the_assembly_of_the_proxy() -> None:
    world = World()
    held, other = world.convened(days=1), world.convened(days=2)
    world.grant(held)

    # The limit counts what they may read: the later assembly does not use it up.
    assert world.reading().list(COMMUNITY, TENANT, 1) == [held]
    assert world.reading().assembly(COMMUNITY, held.id, TENANT) == held
    with pytest.raises(AssemblyNotFound) as hidden:
        world.reading().assembly(COMMUNITY, other.id, TENANT)
    with pytest.raises(AssemblyNotFound) as missing:
        world.reading().assembly(COMMUNITY, AssemblyId(uuid4()), TENANT)
    assert str(hidden.value) == str(missing.value)  # nothing says that the other one exists


@pytest.mark.parametrize("ending", [ProxyStatus.REVOKED, ProxyStatus.VOID, "grantor sold"])
def test_a_proxy_that_stopped_counting_stops_reading_at_once(ending: ProxyStatus | str) -> None:
    world = World()
    held = world.convened()
    world.grant(held)
    if isinstance(ending, ProxyStatus):
        world.proxies = [replace(world.proxies[0], status=ending)]
    else:  # the reaction that voids the proxy has not run yet
        world.owners.clear()

    assert world.reading().list(COMMUNITY, TENANT, 50) == []
    with pytest.raises(AssemblyNotFound):
        world.reading().assembly(COMMUNITY, held.id, TENANT)


def test_staff_with_no_unit_is_refused_even_for_an_assembly_that_does_not_exist() -> None:
    with pytest.raises(MayNotRead):
        World().reading().list(COMMUNITY, GUARD, 50)
    with pytest.raises(MayNotRead):
        World().reading().assembly(COMMUNITY, AssemblyId(uuid4()), GUARD)


def test_my_units_before_the_opening_show_todays_coefficient_and_no_decision() -> None:
    world = World()
    assembly = world.convened()
    world.grant(assembly)

    mine, represented = world.my_units()(COMMUNITY, assembly.id, OWNER)

    # Their own first, whatever the towers are called.
    assert (mine.unit_id, mine.tower, mine.number) == (MINE, "B", "101")
    assert (mine.relation, mine.grantor_name) == ("owner", None)
    assert (represented.unit_id, represented.relation) == (THEIRS, "proxy")
    assert represented.grantor_name == "Nora Vecina"
    assert (mine.coefficient, represented.coefficient) == (Decimal("1.5"), Decimal("2.5"))
    assert [(u.may_vote, u.attendance) for u in (mine, represented)] == [(None, None)] * 2


def test_my_units_after_the_opening_show_what_was_copied_and_the_attendance() -> None:
    """The coefficient changed later and a unit was loaded later: neither counts here."""
    world = World()
    assembly = replace(world.convened(), status=AssemblyStatus.OPEN, opened_at=NOW)
    world.assemblies = [assembly]
    world.copies = [UnitCopy(MINE, Decimal("1.4"), may_vote=False)]
    loaded_later = UnitId(uuid4())
    # Registered by hand: the entry names nobody, and the unit's owner still sees it.
    entry = Attendance(
        id=AttendanceId(uuid4()),
        community_id=COMMUNITY,
        assembly_id=assembly.id,
        unit_id=MINE,
        method=Method.MANUAL,
        person_id=None,
        registered_by=uuid4(),
        arrived_at=NOW,
    )
    world.attendances = [entry]
    owner = replace(OWNER, owned=frozenset({MINE, loaded_later}))

    (only,) = world.my_units()(COMMUNITY, assembly.id, owner)

    assert (only.unit_id, only.coefficient, only.may_vote) == (MINE, Decimal("1.4"), False)
    assert only.attendance == entry


def test_a_unit_owned_and_also_represented_is_one_row_as_its_owner() -> None:
    """A co-owner names the other co-owner."""
    world = World(owners={(NEIGHBOUR, MINE)})
    assembly = world.convened()
    world.grant(assembly, unit=MINE)

    (only,) = world.my_units()(COMMUNITY, assembly.id, OWNER)

    assert (only.relation, only.grantor_name) == ("owner", None)


def test_a_convener_with_no_unit_stands_for_none() -> None:
    world = World()
    assembly = world.convened()

    assert world.my_units()(COMMUNITY, assembly.id, CONVENER) == []
    assert world.my_units()(COMMUNITY, assembly.id, PLATFORM) == []


def test_the_terms_follow_the_rules_until_the_opening_freezes_them() -> None:
    agreed = CommunityRules(outstanding_items_deadline_days=3, max_proxies_per_person=1)
    changed = CommunityRules(
        outstanding_items_deadline_days=5,
        max_proxies_per_person=4,
        unit_with_outstanding_items_may_vote=True,
    )
    waiting = World().convened()
    opened = replace(waiting, status=AssemblyStatus.OPEN, rules=rules_snapshot(agreed))

    before, after = terms_of(waiting, changed), terms_of(opened, changed)

    assert before.good_standing_deadline == NOW - timedelta(days=5)
    assert (before.max_proxies_per_person, before.unit_with_outstanding_items_may_vote) == (4, True)
    assert after.good_standing_deadline == NOW - timedelta(days=3)
    assert (after.max_proxies_per_person, after.unit_with_outstanding_items_may_vote) == (1, False)
