"""Temporary passes without a database: the window, the tokens and the use cases over fakes."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from tests.gatehouse.unit.test_use_cases import (
    COMMUNITY,
    KEYS,
    NOW,
    PERSON,
    TODAY,
    UNIT,
    FakeEvents,
    FakeGates,
    FakeQrs,
    FakeResidency,
    FakeUnits,
)

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.application.entries import (
    EntryRefused,
    GateEntries,
    PassEntries,
    QrEntries,
)
from mi_conjunto.gatehouse.application.ports import (
    GateNotFound,
    NotAllowedToVoid,
    QrNotFound,
    RateLimited,
    TooManyActive,
    UnitNotFound,
)
from mi_conjunto.gatehouse.application.temporary_passes import TemporaryPasses
from mi_conjunto.gatehouse.application.visitor_qrs import (
    ADDRESS_LIMIT_PER_HOUR,
    PERSON_LIMIT_PER_HOUR,
)
from mi_conjunto.gatehouse.domain.tokens import PassTokens, QrTokens
from mi_conjunto.gatehouse.domain.visit import (
    Gate,
    GateId,
    InvalidGatehouseInput,
    PassId,
    PassView,
    QrStatus,
    Refusal,
    TemporaryPass,
    VisitorId,
    pass_window,
)
from mi_conjunto.shared.api import ManualClock

# 2026-03-01 15:00 UTC is 10:00 in Bogota.
MIDNIGHT = datetime(2026, 3, 1, 5, tzinfo=UTC)


class FakePasses:
    def __init__(self) -> None:
        self.views: dict[PassId, PassView] = {}
        self.ips: dict[PassId, str | None] = {}
        self.documents: dict[VisitorId, str] = {}

    def add(self, issued: TemporaryPass, visitor_name: str, issued_ip: str | None) -> None:
        self.views[issued.id] = PassView(issued, visitor_name)
        self.ips[issued.id] = issued_ip

    def get(self, community_id: CommunityId, pass_id: PassId) -> PassView | None:
        return self.views.get(pass_id)

    def list_for_unit(self, community_id: CommunityId, unit_id: UnitId) -> Sequence[PassView]:
        return [v for v in self.views.values() if v.temporary_pass.unit_id == unit_id]

    def count_active(self, community_id: CommunityId, unit_id: UnitId, now: datetime) -> int:
        return sum(
            1
            for v in self.views.values()
            if v.temporary_pass.unit_id == unit_id
            and v.temporary_pass.status is QrStatus.ACTIVE
            and v.temporary_pass.valid_until > now
        )

    def count_issued_by(self, community_id: CommunityId, person_id: UUID, since: datetime) -> int:
        return sum(
            1
            for v in self.views.values()
            if v.temporary_pass.issued_by == person_id and v.temporary_pass.issued_at >= since
        )

    def count_issued_from(self, community_id: CommunityId, issued_ip: str, since: datetime) -> int:
        return sum(
            1
            for p, ip in self.ips.items()
            if ip == issued_ip and self.views[p].temporary_pass.issued_at >= since
        )

    def void(self, community_id: CommunityId, pass_id: PassId, at: datetime, reason: str) -> bool:
        view = self.views[pass_id]
        if view.temporary_pass.status is not QrStatus.ACTIVE:
            return False
        voided = replace(
            view.temporary_pass, status=QrStatus.VOID, voided_at=at, void_reason=reason
        )
        self.views[pass_id] = PassView(voided, view.visitor_name)
        return True

    def void_issued_by(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime, reason: str
    ) -> int:
        ids = [
            p
            for p, v in self.views.items()
            if v.temporary_pass.issued_by == person_id and v.temporary_pass.unit_id == unit_id
        ]
        return sum(self.void(community_id, p, at, reason) for p in ids)

    def void_of_visitor(
        self, community_id: CommunityId, visitor_id: VisitorId, at: datetime, reason: str
    ) -> int:
        ids = [p for p, v in self.views.items() if v.temporary_pass.visitor_id == visitor_id]
        return sum(self.void(community_id, p, at, reason) for p in ids)

    def take_document(
        self, community_id: CommunityId, visitor_id: VisitorId, document: str, document_hmac: str
    ) -> None:
        self.documents[visitor_id] = document_hmac

    def document_hmac_of(self, community_id: CommunityId, visitor_id: VisitorId) -> str | None:
        return self.documents.get(visitor_id)

    def hold_active(self, community_id: CommunityId, pass_id: PassId) -> bool:
        view = self.views.get(pass_id)
        return view is not None and view.temporary_pass.status is QrStatus.ACTIVE


def test_a_window_is_whole_local_days_and_lasts_the_rule() -> None:
    first, until = pass_window(TODAY, 1)
    assert (first, until) == (MIDNIGHT, MIDNIGHT + timedelta(days=1))
    assert pass_window(TODAY, 2)[1] == MIDNIGHT + timedelta(days=2)


def a_pass(days: int = 1, status: QrStatus = QrStatus.ACTIVE) -> TemporaryPass:
    valid_from, valid_until = pass_window(date(2026, 3, 2), days)
    return TemporaryPass(
        PassId(uuid4()),
        COMMUNITY,
        UNIT,
        VisitorId(uuid4()),
        PERSON,
        valid_from,
        valid_until,
        days,
        status,
        NOW,
    )


def test_a_pass_is_refused_before_after_and_when_void_but_never_as_used() -> None:
    issued = a_pass(days=2)
    start = issued.valid_from
    assert issued.refusal(start - timedelta(seconds=1)) is Refusal.NOT_YET
    assert issued.refusal(start) is None
    assert issued.refusal(start + timedelta(days=2) - timedelta(seconds=1)) is None
    assert issued.refusal(start + timedelta(days=2)) is Refusal.EXPIRED
    assert a_pass(status=QrStatus.VOID).refusal(start) is Refusal.VOID


def test_pass_tokens_and_qr_tokens_never_parse_as_each_other() -> None:
    pass_id = uuid4()
    token = PassTokens(KEYS).issue(COMMUNITY, pass_id)
    assert PassTokens(KEYS).parse(COMMUNITY, token) == pass_id
    assert QrTokens(KEYS).parse(COMMUNITY, token) is None
    assert PassTokens(KEYS).parse(COMMUNITY, QrTokens(KEYS).issue(COMMUNITY, pass_id)) is None
    assert PassTokens(KEYS).parse(CommunityId(uuid4()), token) is None
    assert len({KEYS.qr, KEYS.document, KEYS.address, KEYS.temporary_pass}) == 4


def issue(use: TemporaryPasses, *, person: UUID = PERSON, ip: str | None = None) -> PassView:
    return use.issue(COMMUNITY, UNIT, person, "Ana", TODAY, ip)


def test_issuing_copies_the_rules_days_and_stores_the_cleaned_name() -> None:
    use = TemporaryPasses(FakePasses(), FakeUnits(), ManualClock(NOW))

    view = use.issue(COMMUNITY, UNIT, PERSON, " Ana   Gil ", TODAY, None)

    assert view.visitor_name == "Ana Gil"
    assert view.temporary_pass.days == 2  # `FakeUnits` has the rule at 2
    assert (view.temporary_pass.valid_from, view.temporary_pass.valid_until) == (
        MIDNIGHT,
        MIDNIGHT + timedelta(days=2),
    )
    assert use.list(COMMUNITY, UNIT) == [view]


def test_issuing_refuses_a_bad_day_an_unknown_unit_and_a_full_unit() -> None:
    passes = FakePasses()
    use = TemporaryPasses(passes, FakeUnits(), ManualClock(NOW))
    with pytest.raises(InvalidGatehouseInput):
        use.issue(COMMUNITY, UNIT, PERSON, "Ana", TODAY - timedelta(days=1), None)
    with pytest.raises(UnitNotFound):
        TemporaryPasses(passes, FakeUnits(exists=False), ManualClock(NOW)).issue(
            COMMUNITY, UNIT, PERSON, "Ana", TODAY, None
        )
    for _ in range(3):  # `FakeUnits` caps passes at 3
        issue(use)
    with pytest.raises(TooManyActive):
        issue(use)


def test_a_pass_past_its_end_frees_its_place() -> None:
    clock = ManualClock(NOW)
    use = TemporaryPasses(FakePasses(), FakeUnits(), clock)
    for _ in range(3):
        issue(use)
    clock.advance(timedelta(days=2))
    use.issue(COMMUNITY, UNIT, PERSON, "Ana", TODAY + timedelta(days=2), None)


def test_rate_limits_per_person_and_per_address() -> None:
    clock = ManualClock(NOW)
    use = TemporaryPasses(FakePasses(), FakeUnits(), clock)
    # the unit cap is not the subject here: spread the passes over many units
    units = [UnitId(uuid4()) for _ in range(ADDRESS_LIMIT_PER_HOUR + 1)]
    for n in range(PERSON_LIMIT_PER_HOUR):
        use.issue(COMMUNITY, units[n], PERSON, "Ana", TODAY, None)
    with pytest.raises(RateLimited):
        use.issue(COMMUNITY, units[-1], PERSON, "Ana", TODAY, None)
    for n in range(ADDRESS_LIMIT_PER_HOUR):
        use.issue(COMMUNITY, units[n], uuid4(), "Ana", TODAY, "h" * 32)
    with pytest.raises(RateLimited):
        use.issue(COMMUNITY, units[-1], uuid4(), "Ana", TODAY, "h" * 32)


def test_who_may_void_a_pass() -> None:
    use = TemporaryPasses(FakePasses(), FakeUnits(), ManualClock(NOW))
    view = issue(use)
    pass_id = view.temporary_pass.id
    with pytest.raises(NotAllowedToVoid):
        use.void(COMMUNITY, UNIT, pass_id, person_id=uuid4(), is_titular=False, can_manage=False)
    with pytest.raises(QrNotFound):
        use.void(
            COMMUNITY, UnitId(uuid4()), pass_id, person_id=PERSON, is_titular=True, can_manage=True
        )
    with pytest.raises(QrNotFound):
        use.void(
            COMMUNITY, UNIT, PassId(uuid4()), person_id=PERSON, is_titular=True, can_manage=True
        )
    first = use.void(COMMUNITY, UNIT, pass_id, person_id=PERSON, is_titular=False, can_manage=False)
    again = use.void(COMMUNITY, UNIT, pass_id, person_id=None, is_titular=False, can_manage=True)
    assert first.temporary_pass.status is QrStatus.VOID is again.temporary_pass.status


def entries_setup(
    *, titular: bool = True, clock: ManualClock | None = None
) -> tuple[FakePasses, GateId, GateEntries, str, ManualClock]:
    clock = clock or ManualClock(NOW)
    passes, gates = FakePasses(), FakeGates()
    gate = Gate(GateId(uuid4()), COMMUNITY, "Main")
    gates.add(gate)
    view = issue(TemporaryPasses(passes, FakeUnits(), clock))
    residency = FakeResidency(titular)
    units = FakeUnits()
    events = FakeEvents()
    entries = GateEntries(
        QrEntries(FakeQrs(), gates, units, residency, KEYS, events, clock),
        PassEntries(passes, gates, units, residency, KEYS, events, clock),
        KEYS,
    )
    return (
        passes,
        gate.id,
        entries,
        PassTokens(KEYS).issue(COMMUNITY, view.temporary_pass.id),
        clock,
    )


def test_a_pass_lets_the_same_person_in_many_times_and_takes_the_document() -> None:
    passes, gate, entries, token, _ = entries_setup()

    first = entries.admit(COMMUNITY, gate, token, " 123456 ")
    second = entries.admit(COMMUNITY, gate, token, None)

    assert (first.tower, first.number, first.visitor_name) == ("A", "101", "Ana")
    assert second == first
    assert list(passes.documents.values()) == [KEYS.hash_document("123456")]


def test_a_pass_stops_working_when_its_days_are_over() -> None:
    _, gate, entries, token, clock = entries_setup()
    clock.advance(timedelta(days=1))
    assert entries.admit(COMMUNITY, gate, token, None).number == "101"  # day 2 of 2
    clock.advance(timedelta(days=1))
    with pytest.raises(EntryRefused) as refused:
        entries.admit(COMMUNITY, gate, token, None)
    assert refused.value.reason is Refusal.EXPIRED


def test_a_pass_is_refused_when_void_or_when_its_issuer_lost_access() -> None:
    passes, gate, entries, token, _ = entries_setup(titular=False)
    with pytest.raises(EntryRefused) as lost:
        entries.admit(COMMUNITY, gate, token, None)
    assert lost.value.reason is Refusal.ISSUER_LOST_ACCESS

    passes, gate, entries, token, _ = entries_setup()
    passes.void(COMMUNITY, next(iter(passes.views)), NOW, "test")
    with pytest.raises(EntryRefused) as void:
        entries.admit(COMMUNITY, gate, token, None)
    assert void.value.reason is Refusal.VOID


def test_unknown_tokens_and_gates_and_bad_documents_spend_nothing() -> None:
    passes, gate, entries, token, _ = entries_setup()
    with pytest.raises(QrNotFound):
        entries.admit(COMMUNITY, gate, "nonsense", None)
    with pytest.raises(QrNotFound):
        entries.admit(COMMUNITY, gate, PassTokens(KEYS).issue(COMMUNITY, uuid4()), None)
    with pytest.raises(GateNotFound):
        entries.admit(COMMUNITY, GateId(uuid4()), token, None)
    with pytest.raises(InvalidGatehouseInput):
        entries.admit(COMMUNITY, gate, token, "1")
    assert passes.documents == {}


def test_a_pass_voided_after_it_was_read_as_active_is_still_refused() -> None:
    passes, gate, entries, token, _ = entries_setup()
    # The admission read the pass as active; the void commits before it takes the lock.
    passes.hold_active = lambda community_id, pass_id: False  # type: ignore[method-assign]  # test double
    with pytest.raises(EntryRefused) as refused:
        entries.admit(COMMUNITY, gate, token, None)
    assert refused.value.reason is Refusal.VOID
