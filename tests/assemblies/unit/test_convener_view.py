"""What whoever convenes reads to run an assembly (B1, B5 and B6 of the convener): the live
quorum, the checks of the opening, the units and who may ask for them.

The use cases run over fakes that only store rows; every rule is the real code."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mi_conjunto.assemblies.application.convene import Assemblies
from mi_conjunto.assemblies.application.convener_view import ConvenerView
from mi_conjunto.assemblies.application.ports import (
    AssemblyRepository,
    AttendanceRepository,
    Census,
    Notices,
)
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId, AssemblyStatus
from mi_conjunto.assemblies.domain.opening import (
    CoefficientsOutOfTolerance,
    DeadlineNotReached,
    NotConvened,
    NotTheDay,
    UnitCopy,
    UnitsMismatch,
    plan_opening,
)
from mi_conjunto.assemblies.domain.question import AssemblyNotOpen
from mi_conjunto.assemblies.routes import router as assemblies_router
from mi_conjunto.assemblies.routes_convener import router
from mi_conjunto.communities.api import (
    CommunityId,
    CommunityRules,
    NoticeTooShort,
    UnitId,
    check_notice_period,
)
from mi_conjunto.identity.adapters.web import current_account_id
from mi_conjunto.residents.adapters import access
from mi_conjunto.residents.api import Permission, PersonId
from mi_conjunto.residents.domain.actor import Standing
from mi_conjunto.shared.adapters.web import app_clock, db_session
from mi_conjunto.shared.api import ManualClock

COMMUNITY = CommunityId(uuid4())
MEETING = datetime(2027, 1, 21, 0, tzinfo=UTC)  # January 20, 7:00 p. m. in Colombia
A1, A2, B1 = UnitId(uuid4()), UnitId(uuid4()), UnitId(uuid4())
HUNDRED = {A1: Decimal("50"), A2: Decimal("49.999999"), B1: Decimal("0.000001")}


@dataclass
class World:
    """What PostgreSQL and the other modules hold, as the ports the use cases ask."""

    assembly: Assembly
    copies: list[UnitCopy] = field(default_factory=list)
    arrived: set[UnitId] = field(default_factory=set)
    coefficients_now: dict[UnitId, Decimal] = field(default_factory=lambda: dict(HUNDRED))

    def get(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly | None:
        return self.assembly if assembly_id == self.assembly.id else None

    def present(self, community_id: CommunityId, assembly_id: AssemblyId) -> Sequence[UnitCopy]:
        return [copy for copy in self.copies if copy.unit_id in self.arrived]

    def community_labels(self, community_id: CommunityId) -> dict[UnitId, tuple[str, str]]:
        return {A1: ("A", "1"), A2: ("A", "2"), B1: ("B", "1")}

    def copied(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, UnitCopy]:
        return {copy.unit_id: copy for copy in self.copies if copy.unit_id in unit_ids}

    def coefficients(self, community_id: CommunityId) -> dict[UnitId, Decimal]:
        return self.coefficients_now

    def view(self, now: datetime = MEETING) -> ConvenerView:
        return ConvenerView(
            cast(AssemblyRepository, self),
            cast(AttendanceRepository, self),
            self,
            cast(Census, self),
            lambda community_id: CommunityRules(),
            ManualClock(now),
        )


def convened(status: AssemblyStatus = AssemblyStatus.CONVENED) -> Assembly:
    return Assembly(
        id=AssemblyId(uuid4()),
        community_id=COMMUNITY,
        title="Ordinaria",
        location=None,
        scheduled_at=MEETING,
        status=status,
        convened_by=uuid4(),
        created_at=MEETING,
        notice_queued_at=MEETING,
        whatsapp_text="",
    )


def opened(*copies: UnitCopy, status: AssemblyStatus = AssemblyStatus.OPEN) -> World:
    total = sum((copy.coefficient for copy in copies), Decimal(0))
    assembly = replace(
        convened(status), opened_at=MEETING, units_confirmed=len(copies), coefficient_total=total
    )
    return World(assembly, copies=list(copies))


@pytest.mark.parametrize(
    ("half", "rest"),
    [("50", "49.999999"), ("49.98", "49.979999")],  # half of what is loaded, not of 100
)
def test_exactly_half_is_no_quorum_and_the_smallest_coefficient_above_is(
    half: str, rest: str
) -> None:
    world = opened(
        UnitCopy(A1, Decimal(half), may_vote=False),  # it owes: present all the same
        UnitCopy(A2, Decimal(rest), may_vote=True),
        UnitCopy(B1, Decimal("0.000001"), may_vote=True),
    )
    world.arrived = {A1}
    at_half = world.view().quorum(COMMUNITY, world.assembly.id)
    world.arrived = {A1, B1}
    above = world.view().quorum(COMMUNITY, world.assembly.id)

    assert (at_half.present_coefficient * 2, at_half.reached) == (at_half.total_coefficient, False)
    assert (at_half.units_present, at_half.units_total, at_half.units_not_voting) == (1, 3, 1)
    assert (above.present_coefficient, above.reached) == (Decimal(half) + Decimal("0.000001"), True)
    assert (above.units_present, above.units_not_voting) == (2, 1)


def test_the_units_not_voting_are_the_present_ones_only() -> None:
    world = opened(
        UnitCopy(B1, Decimal(40), may_vote=False),
        UnitCopy(A1, Decimal(30), may_vote=False),
        UnitCopy(A2, Decimal(30), may_vote=True),
    )
    world.arrived = {A2, B1}

    found = world.view().not_voting(COMMUNITY, world.assembly.id)

    assert [(unit.unit_id, unit.tower, unit.number) for unit in found] == [(B1, "B", "1")]


def test_the_quorum_is_read_once_opened_and_also_after_closing() -> None:
    for status in (AssemblyStatus.CONVENED, AssemblyStatus.CANCELLED):
        world = World(convened(status))
        with pytest.raises(AssemblyNotOpen):
            world.view().quorum(COMMUNITY, world.assembly.id)
        with pytest.raises(AssemblyNotOpen):
            world.view().not_voting(COMMUNITY, world.assembly.id)

    closed = opened(UnitCopy(A1, Decimal(100), may_vote=False), status=AssemblyStatus.CLOSED)
    closed.arrived = {A1}
    assert closed.view().quorum(COMMUNITY, closed.assembly.id).reached
    assert len(closed.view().not_voting(COMMUNITY, closed.assembly.id)) == 1


def test_a_unit_loaded_after_the_opening_is_not_one_of_the_assembly() -> None:
    waiting = World(convened())
    world = opened(UnitCopy(B1, Decimal(50), may_vote=True), UnitCopy(A1, Decimal(50), True))

    def listed(of: World) -> list[UnitId]:
        return [unit.unit_id for unit in of.view().units(COMMUNITY, of.assembly.id)]

    assert listed(waiting) == [A1, A2, B1]
    assert listed(world) == [A1, B1]  # by tower and number, without the one loaded later


LATE = datetime(2027, 1, 21, 4, 59, 55, tzinfo=UTC)  # 11:59:55 p. m. of January 20
MIDNIGHT = datetime(2027, 1, 20, 5, tzinfo=UTC)  # when January 20 starts in Colombia
SHORT = {A1: Decimal("50"), A2: Decimal("49.95")}


@pytest.mark.parametrize(
    ("scheduled_at", "now", "coefficients", "failing", "refusal"),
    [
        (MEETING, MIDNIGHT, HUNDRED, None, None),
        (MEETING, MIDNIGHT + timedelta(days=1, microseconds=-1), SHORT, None, None),
        # Ten seconds after the deadline of the day before: it is already the day.
        (LATE, MIDNIGHT + timedelta(seconds=5), HUNDRED, "deadline_passed", DeadlineNotReached),
        (LATE, MIDNIGHT + timedelta(seconds=5, microseconds=1), HUNDRED, None, None),
        (MEETING, MIDNIGHT - timedelta(microseconds=1), HUNDRED, "is_the_day", NotTheDay),
        (MEETING, MIDNIGHT + timedelta(days=1), HUNDRED, "is_the_day", NotTheDay),
        (
            MEETING,
            MEETING,
            {**SHORT, A2: Decimal("49.949999")},
            "coefficients_ok",
            CoefficientsOutOfTolerance,
        ),
        (
            MEETING,
            MEETING,
            {**SHORT, A2: Decimal("50.050001")},
            "coefficients_ok",
            CoefficientsOutOfTolerance,
        ),
    ],
)
def test_the_check_says_what_opening_would_answer(
    scheduled_at: datetime,
    now: datetime,
    coefficients: dict[UnitId, Decimal],
    failing: str | None,
    refusal: type[Exception] | None,
) -> None:
    world = World(
        replace(convened(), scheduled_at=scheduled_at), coefficients_now=dict(coefficients)
    )

    check = world.view(now).opening_check(COMMUNITY, world.assembly.id)

    def open_with(confirmed: int) -> None:
        plan_opening(
            scheduled_at=scheduled_at,
            now=now,
            rules=CommunityRules(),
            units_confirmed=confirmed,
            coefficients=coefficients,
            in_good_standing=[],
        )

    checks = ("deadline_passed", "is_the_day", "coefficients_ok")
    assert [name for name in checks if not getattr(check, name)] == ([failing] if failing else [])
    assert check.opens_on == date(2027, 1, 20)
    assert check.good_standing_deadline == scheduled_at - timedelta(days=1)
    assert check.coefficient_total == sum(coefficients.values())
    if refusal is None:
        open_with(check.units_loaded)
        with pytest.raises(UnitsMismatch):
            open_with(check.units_loaded + 1)
    else:
        with pytest.raises(refusal) as refused:
            open_with(check.units_loaded)
        if isinstance(refused.value, NotTheDay):  # says whether to wait or to convene again
            assert refused.value.passed is (now > MEETING)


@pytest.mark.parametrize(
    "status", [AssemblyStatus.OPEN, AssemblyStatus.CLOSED, AssemblyStatus.CANCELLED]
)
def test_only_an_assembly_waiting_to_open_is_checked(status: AssemblyStatus) -> None:
    world = World(convened(status))

    with pytest.raises(NotConvened):
        world.view().opening_check(COMMUNITY, world.assembly.id)


def test_the_earliest_date_is_the_first_one_convening_accepts() -> None:
    rules = CommunityRules(min_notice_days=20)
    assemblies = Assemblies(
        cast(AssemblyRepository, None),
        lambda community_id: rules,
        cast(Notices, None),
        ManualClock(MEETING),
    )

    notice = assemblies.notice(COMMUNITY)

    assert (notice.min_days, notice.earliest_at) == (20, MEETING + timedelta(days=20))
    check_notice_period(MEETING, notice.earliest_at, rules)
    with pytest.raises(NoticeTooShort):
        check_notice_period(MEETING, notice.earliest_at - timedelta(microseconds=1), rules)


@pytest.mark.parametrize(
    ("route", "held", "status"),
    [
        ("convening-rules", {Permission.UNITS_MANAGE}, 403),
        ("{id}/opening-check", {Permission.UNITS_MANAGE}, 403),
        ("{id}/quorum", {Permission.UNITS_MANAGE}, 403),
        ("{id}/units", {Permission.UNITS_MANAGE}, 403),
        ("{id}/units", {Permission.EVENTS_CONVENE}, 404),  # let in: no such assembly
        # Which units may not vote reveals who has outstanding items: both permissions.
        ("{id}/attendance/not-voting", {Permission.UNITS_MANAGE}, 403),
        ("{id}/attendance/not-voting", {Permission.EVENTS_CONVENE}, 403),
        ("{id}/attendance/not-voting", {Permission.EVENTS_CONVENE, Permission.UNITS_MANAGE}, 404),
    ],
)
def test_who_may_ask_for_each_reading(
    monkeypatch: pytest.MonkeyPatch, route: str, held: set[Permission], status: int
) -> None:
    person = PersonId(uuid4())
    standings = SimpleNamespace(load=lambda *_: Standing(person, frozenset(held), ()))
    memberships = SimpleNamespace(person_of=lambda *_: person)
    monkeypatch.setattr(access, "is_platform_administrator", lambda *_: False)
    monkeypatch.setattr(access, "PostgresMembershipRepository", lambda _: memberships)
    monkeypatch.setattr(access, "PostgresStandings", lambda _: standings)
    monkeypatch.setattr(access, "in_community", lambda *_: nullcontext())
    session = MagicMock()
    session.scalars.return_value.one_or_none.return_value = None  # no assembly has that id
    app = FastAPI()
    app.include_router(assemblies_router)
    app.include_router(router)
    app.dependency_overrides = {
        current_account_id: uuid4,
        db_session: lambda: session,
        app_clock: lambda: ManualClock(MEETING),
    }

    answer = TestClient(app).get(f"/communities/{COMMUNITY}/assemblies/{route.format(id=uuid4())}")

    assert answer.status_code == status, answer.text
