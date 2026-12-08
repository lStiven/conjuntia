"""Household and authorised entries, exits and the job that ships the log, over fakes."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from uuid import UUID, uuid4

import pytest
from tests.gatehouse.unit.test_temporary_passes import FakePasses
from tests.gatehouse.unit.test_use_cases import (
    COMMUNITY,
    KEYS,
    NOW,
    PERSON,
    UNIT,
    FakeEvents,
    FakeGates,
    FakeQrs,
    FakeResidency,
    FakeUnits,
    issue,
)

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.adapters.ship_gate_event import ShipGateEventHandler
from mi_conjunto.gatehouse.application.entries import EntryRefused
from mi_conjunto.gatehouse.application.gate_movements import GateMovements, NotAResident
from mi_conjunto.gatehouse.application.ports import GateNotFound, QrNotFound, UnitNotFound
from mi_conjunto.gatehouse.application.temporary_passes import TemporaryPasses
from mi_conjunto.gatehouse.application.visitor_qrs import VisitorQrs
from mi_conjunto.gatehouse.domain.gate_log import (
    EventKind,
    GateEvent,
    GateEventId,
    Via,
    new_event,
)
from mi_conjunto.gatehouse.domain.tokens import PassTokens, QrTokens
from mi_conjunto.gatehouse.domain.visit import (
    Gate,
    GateId,
    InvalidGatehouseInput,
    Refusal,
    VisitorId,
)
from mi_conjunto.shared.api import Job, ManualClock, PermanentJobError


class FakeVisitors:
    def __init__(self) -> None:
        self.added: dict[VisitorId, tuple[str, str, str]] = {}

    def add(
        self,
        community_id: CommunityId,
        visitor_id: VisitorId,
        name: str,
        document: str,
        document_hmac: str,
    ) -> None:
        self.added[visitor_id] = (name, document, document_hmac)


class Setup:
    def __init__(self, *, resident: bool = True, unit_exists: bool = True) -> None:
        self.clock = ManualClock(NOW)
        self.events = FakeEvents()
        self.qrs = FakeQrs()
        self.passes = FakePasses()
        self.visitors = FakeVisitors()
        gates = FakeGates()
        self.gate = Gate(GateId(uuid4()), COMMUNITY, "Main")
        gates.add(self.gate)
        self.units = FakeUnits(exists=unit_exists)
        self.use = GateMovements(
            gates,
            self.units,
            FakeResidency(resident),
            self.visitors,
            self.qrs,
            self.passes,
            KEYS,
            self.events,
            self.clock,
        )


def test_a_household_member_enters_and_leaves_without_authorisation_and_both_are_logged() -> None:
    s = Setup()

    entered = s.use.household(COMMUNITY, s.gate.id, UNIT, PERSON, EventKind.ENTRY)
    left = s.use.household(COMMUNITY, s.gate.id, UNIT, PERSON, EventKind.EXIT)

    assert (entered.tower, entered.number) == ("A", "101") == (left.tower, left.number)
    assert [(e.kind, e.via, e.visitor_ref) for e in s.events.added] == [
        (EventKind.ENTRY, Via.HOUSEHOLD, None),
        (EventKind.EXIT, Via.HOUSEHOLD, None),
    ]


def test_a_stranger_gate_or_unit_that_does_not_exist_writes_nothing() -> None:
    s = Setup(resident=False)
    with pytest.raises(NotAResident):
        s.use.household(COMMUNITY, s.gate.id, UNIT, PERSON, EventKind.ENTRY)
    with pytest.raises(GateNotFound):
        s.use.household(COMMUNITY, GateId(uuid4()), UNIT, PERSON, EventKind.ENTRY)
    missing = Setup(unit_exists=False)
    with pytest.raises(UnitNotFound):
        missing.use.household(COMMUNITY, missing.gate.id, UNIT, PERSON, EventKind.ENTRY)
    assert s.events.added == []


def test_an_authorised_entry_stores_the_visitor_and_logs_who_authorised() -> None:
    s = Setup()
    resident = uuid4()

    admitted = s.use.authorised(COMMUNITY, s.gate.id, UNIT, " Ana  Gil ", " ab1234 ", resident)

    assert (admitted.tower, admitted.number, admitted.visitor_name) == ("A", "101", "Ana Gil")
    (event,) = s.events.added
    assert (event.kind, event.via, event.authorised_by) == (
        EventKind.ENTRY,
        Via.AUTHORIZED,
        resident,
    )
    assert event.visitor_ref is not None
    name, document, hmac = s.visitors.added[VisitorId(event.visitor_ref)]
    assert (name, document, hmac) == ("Ana Gil", "AB1234", KEYS.hash_document("AB1234"))
    assert event.document_hmac == hmac


def test_an_authorised_entry_needs_a_valid_visitor_and_a_resident_of_the_unit() -> None:
    s = Setup()
    with pytest.raises(InvalidGatehouseInput):
        s.use.authorised(COMMUNITY, s.gate.id, UNIT, " ", "AB1234", uuid4())
    with pytest.raises(InvalidGatehouseInput):
        s.use.authorised(COMMUNITY, s.gate.id, UNIT, "Ana", "1", uuid4())
    s2 = Setup(resident=False)
    with pytest.raises(NotAResident):
        s2.use.authorised(COMMUNITY, s2.gate.id, UNIT, "Ana", "AB1234", uuid4())
    assert s.events.added == [] and s2.visitors.added == {}


def test_a_visitor_leaves_with_a_used_code_even_when_it_is_void_or_expired() -> None:
    s = Setup()
    view = issue(VisitorQrs(s.qrs, s.units, s.clock))
    token = QrTokens(KEYS).issue(COMMUNITY, view.qr.id)
    with pytest.raises(EntryRefused) as outside:
        s.use.exit_with_token(COMMUNITY, s.gate.id, token, None)
    assert outside.value.reason is Refusal.NOT_INSIDE

    s.qrs.entered.add(view.qr.id)
    s.qrs.void(COMMUNITY, view.qr.id, NOW, "test")
    left = s.use.exit_with_token(COMMUNITY, s.gate.id, token, " ab1234 ")

    assert (left.tower, left.number) == ("A", "101")
    (event,) = s.events.added
    assert (event.kind, event.via, event.visitor_ref) == (
        EventKind.EXIT,
        Via.QR,
        view.qr.visitor_id,
    )
    assert event.document_hmac == KEYS.hash_document("AB1234")


def test_a_visitor_leaves_with_a_pass_and_unknown_tokens_and_gates_are_refused() -> None:
    s = Setup()
    made = TemporaryPasses(s.passes, s.units, s.clock).issue(
        COMMUNITY, UNIT, PERSON, "Ana", NOW.date(), None
    )
    token = PassTokens(KEYS).issue(COMMUNITY, made.temporary_pass.id)

    s.use.exit_with_token(COMMUNITY, s.gate.id, token, None)

    assert [(e.kind, e.via) for e in s.events.added] == [(EventKind.EXIT, Via.PASS)]
    with pytest.raises(QrNotFound):
        s.use.exit_with_token(COMMUNITY, s.gate.id, "nonsense", None)
    with pytest.raises(QrNotFound):
        s.use.exit_with_token(
            COMMUNITY, s.gate.id, PassTokens(KEYS).issue(COMMUNITY, uuid4()), None
        )
    with pytest.raises(QrNotFound):
        s.use.exit_with_token(COMMUNITY, s.gate.id, QrTokens(KEYS).issue(COMMUNITY, uuid4()), None)
    with pytest.raises(GateNotFound):
        s.use.exit_with_token(COMMUNITY, GateId(uuid4()), token, None)
    assert len(s.events.added) == 1


class FakeStore:
    def __init__(self) -> None:
        self.puts: list[GateEvent] = []

    def put(self, event: GateEvent) -> None:
        self.puts.append(event)

    def of_unit(self, community_id: CommunityId, unit_id: UnitId, limit: int) -> list[GateEvent]:
        return []

    def of_gate(
        self, community_id: CommunityId, gate_id: GateId, day: date, limit: int
    ) -> list[GateEvent]:
        return []

    def of_document(
        self, community_id: CommunityId, document_hmac: str, limit: int
    ) -> list[GateEvent]:
        return []


class Repo:
    def __init__(self, event: GateEvent | None) -> None:
        self.event = event
        self.delivered: list[tuple[GateEventId, datetime]] = []

    def add(self, event: GateEvent) -> None:  # pragma: no cover - not used here
        raise NotImplementedError

    def get(self, community_id: CommunityId, event_id: GateEventId) -> GateEvent | None:
        return self.event

    def mark_delivered(
        self, community_id: CommunityId, event_id: GateEventId, at: datetime
    ) -> bool:
        self.delivered.append((event_id, at))
        return True


def a_job(event_id: object, community_id: UUID | None = COMMUNITY) -> Job:
    return Job(uuid4(), community_id, "gatehouse.ship_gate_event", {"event_id": event_id}, 1)


def an_event(**changes: object) -> GateEvent:
    event = new_event(COMMUNITY, GateId(uuid4()), EventKind.ENTRY, Via.HOUSEHOLD, UNIT, NOW)
    return replace(event, **changes)  # type: ignore[arg-type]  # test helper, free-form fields


def test_the_job_ships_a_pending_event_once_and_marks_it_delivered() -> None:
    from sqlalchemy.orm import Session

    event = an_event()
    repo, store = Repo(event), FakeStore()
    handler = ShipGateEventHandler(lambda _s: repo, store, ManualClock(NOW))
    session = Session()

    handler(session, a_job(str(event.id)))

    assert store.puts == [event]
    assert repo.delivered == [(event.id, NOW)]


def test_the_job_skips_a_delivered_event_and_fails_for_good_without_one() -> None:
    from sqlalchemy.orm import Session

    delivered = an_event(delivered_at=NOW)
    repo, store = Repo(delivered), FakeStore()
    handler = ShipGateEventHandler(lambda _s: repo, store, ManualClock(NOW))
    session = Session()

    handler(session, a_job(str(delivered.id)))

    assert store.puts == [] and repo.delivered == []
    for job in (a_job(str(uuid4()), None), a_job(123), a_job("not-a-uuid")):
        with pytest.raises(PermanentJobError):
            handler(session, job)
    with pytest.raises(PermanentJobError):
        ShipGateEventHandler(lambda _s: Repo(None), store, ManualClock(NOW))(
            session, a_job(str(uuid4()))
        )
