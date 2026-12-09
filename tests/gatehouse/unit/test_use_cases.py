"""The gatehouse use cases against in-memory fakes: ordering of checks, rate limits, who may
void, and why an entry is refused."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.application.entries import EntryRefused, QrEntries
from mi_conjunto.gatehouse.application.gates import Gates
from mi_conjunto.gatehouse.application.ports import (
    GateNameTaken,
    GateNotFound,
    NotAllowedToVoid,
    QrNotFound,
    RateLimited,
    TooManyActive,
    UnitNotFound,
)
from mi_conjunto.gatehouse.application.visitor_qrs import (
    ADDRESS_LIMIT_PER_HOUR,
    PERSON_LIMIT_PER_HOUR,
    VisitorQrs,
)
from mi_conjunto.gatehouse.domain.gate_log import EventKind, GateEvent, GateEventId, Via
from mi_conjunto.gatehouse.domain.tokens import GatehouseKeys, QrTokens
from mi_conjunto.gatehouse.domain.visit import (
    Gate,
    GateId,
    InvalidGatehouseInput,
    QrId,
    QrStatus,
    QrView,
    Refusal,
    VisitorId,
    VisitQr,
)
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
COMMUNITY = CommunityId(uuid4())
UNIT = UnitId(uuid4())
PERSON = uuid4()
KEYS = GatehouseKeys.derive("k" * 40)
TODAY = date(2026, 3, 1)


class FakeQrs:
    def __init__(self) -> None:
        self.views: dict[QrId, QrView] = {}
        self.names: dict[VisitorId, str] = {}
        self.ips: dict[QrId, str | None] = {}
        self.entered: set[QrId] = set()
        self.documents: dict[VisitorId, str] = {}
        self.issued_at_override: datetime | None = None

    def add(self, qr: VisitQr, visitor_name: str, issued_ip: str | None) -> None:
        self.views[qr.id] = QrView(qr, visitor_name)
        self.ips[qr.id] = issued_ip

    def get(self, community_id: CommunityId, qr_id: QrId) -> QrView | None:
        return self.views.get(qr_id)

    def list_for_unit(self, community_id: CommunityId, unit_id: UnitId) -> Sequence[QrView]:
        return [v for v in self.views.values() if v.qr.unit_id == unit_id]

    def count_active(self, community_id: CommunityId, unit_id: UnitId, today: date) -> int:
        return sum(
            1
            for v in self.views.values()
            if v.qr.unit_id == unit_id and v.qr.status is QrStatus.ACTIVE and v.qr.valid_on >= today
        )

    def count_issued_by(self, community_id: CommunityId, person_id: UUID, since: datetime) -> int:
        return sum(
            1
            for v in self.views.values()
            if v.qr.issued_by == person_id and v.qr.issued_at >= since
        )

    def count_issued_from(self, community_id: CommunityId, issued_ip: str, since: datetime) -> int:
        return sum(
            1
            for q, ip in self.ips.items()
            if ip == issued_ip and self.views[q].qr.issued_at >= since
        )

    def void(self, community_id: CommunityId, qr_id: QrId, at: datetime, reason: str) -> bool:
        view = self.views[qr_id]
        if view.qr.status is not QrStatus.ACTIVE:
            return False
        qr = view.qr
        self.views[qr_id] = QrView(
            VisitQr(
                qr.id,
                qr.community_id,
                qr.unit_id,
                qr.visitor_id,
                qr.issued_by,
                qr.valid_on,
                QrStatus.VOID,
                qr.issued_at,
                at,
                reason,
            ),
            view.visitor_name,
        )
        return True

    def claim_entry(
        self, community_id: CommunityId, qr_id: QrId, gate_id: GateId, at: datetime
    ) -> bool:
        if qr_id in self.entered or self.views[qr_id].qr.status is not QrStatus.ACTIVE:
            return False
        self.entered.add(qr_id)
        return True

    def void_issued_by(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime, reason: str
    ) -> int:
        ids = [
            q
            for q, v in self.views.items()
            if v.qr.issued_by == person_id and v.qr.unit_id == unit_id
        ]
        return sum(self.void(community_id, q, at, reason) for q in ids)

    def void_of_visitor(
        self, community_id: CommunityId, visitor_id: VisitorId, at: datetime, reason: str
    ) -> int:
        ids = [q for q, v in self.views.items() if v.qr.visitor_id == visitor_id]
        return sum(self.void(community_id, q, at, reason) for q in ids)

    def has_entered(self, community_id: CommunityId, qr_id: QrId) -> bool:
        return qr_id in self.entered

    def take_document(
        self, community_id: CommunityId, visitor_id: VisitorId, document: str, document_hmac: str
    ) -> None:
        self.documents[visitor_id] = document_hmac

    def document_hmac_of(self, community_id: CommunityId, visitor_id: VisitorId) -> str | None:
        return self.documents.get(visitor_id)


class FakeEvents:
    def __init__(self) -> None:
        self.added: list[GateEvent] = []

    def add(self, event: GateEvent) -> None:
        self.added.append(event)

    def get(self, community_id: CommunityId, event_id: GateEventId) -> GateEvent | None:
        return next((e for e in self.added if e.id == event_id), None)

    def mark_delivered(
        self, community_id: CommunityId, event_id: GateEventId, at: datetime
    ) -> bool:
        return True

    def authorised_visitor(
        self, community_id: CommunityId, unit_id: UnitId, document_hmac: str
    ) -> tuple[VisitorId, UUID] | None:
        """The latest intercom entry of the unit whose document is the one asked."""
        for event in reversed(self.added):
            if (
                event.unit_id == unit_id
                and event.via is Via.AUTHORIZED
                and event.kind is EventKind.ENTRY
                and event.document_hmac == document_hmac
                and event.visitor_ref is not None
                and event.authorised_by is not None
            ):
                return VisitorId(event.visitor_ref), event.authorised_by
        return None

    def requeue_stale(self, community_id: CommunityId, before: datetime, limit: int) -> int:
        return 0


class FakeUnits:
    def __init__(self, cap: int = 3, exists: bool = True) -> None:
        self.cap = cap
        self.exists = exists

    def lock(self, community_id: CommunityId, unit_id: UnitId) -> bool:
        return self.exists

    def caps(self, community_id: CommunityId) -> tuple[int, int]:
        return self.cap, 3

    def pass_days(self, community_id: CommunityId) -> int:
        return 2

    def label(self, community_id: CommunityId, unit_id: UnitId) -> tuple[str, str]:
        return ("A", "101") if self.exists else ("", "")


class FakeGates:
    def __init__(self) -> None:
        self.gates: dict[GateId, Gate] = {}

    def add(self, gate: Gate) -> bool:
        if any(g.name == gate.name for g in self.gates.values()):
            return False
        self.gates[gate.id] = gate
        return True

    def get(self, community_id: CommunityId, gate_id: GateId) -> Gate | None:
        return self.gates.get(gate_id)

    def list(self, community_id: CommunityId) -> Sequence[Gate]:
        return sorted(self.gates.values(), key=lambda g: g.name)


class FakeResidency:
    def __init__(self, titular: bool = True) -> None:
        self.titular = titular

    def is_titular(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> bool:
        return self.titular

    def has_access(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> bool:
        return self.titular


def issue(use: VisitorQrs, *, person: UUID = PERSON, ip: str | None = None) -> QrView:
    return use.issue(COMMUNITY, UNIT, person, "Juan", TODAY, ip)


def test_issuing_stores_the_visitor_name_cleaned_and_the_code_is_active() -> None:
    qrs = FakeQrs()
    use = VisitorQrs(qrs, FakeUnits(), ManualClock(NOW))

    view = use.issue(COMMUNITY, UNIT, PERSON, "  Juan   Pérez ", TODAY, None)

    assert view.visitor_name == "Juan Pérez"
    assert view.qr.status is QrStatus.ACTIVE
    assert use.list(COMMUNITY, UNIT) == [view]


def test_issuing_refuses_a_bad_day_an_unknown_unit_and_a_full_unit() -> None:
    qrs = FakeQrs()
    use = VisitorQrs(qrs, FakeUnits(cap=1), ManualClock(NOW))
    with pytest.raises(InvalidGatehouseInput):
        use.issue(COMMUNITY, UNIT, PERSON, "Juan", TODAY - timedelta(days=1), None)
    with pytest.raises(UnitNotFound):
        VisitorQrs(qrs, FakeUnits(exists=False), ManualClock(NOW)).issue(
            COMMUNITY, UNIT, PERSON, "Juan", TODAY, None
        )
    issue(use)
    with pytest.raises(TooManyActive):
        issue(use)


def test_a_person_may_issue_twenty_an_hour_and_an_address_sixty() -> None:
    clock = ManualClock(NOW)
    qrs = FakeQrs()
    use = VisitorQrs(qrs, FakeUnits(cap=100), clock)
    for _ in range(PERSON_LIMIT_PER_HOUR):
        issue(use)
    with pytest.raises(RateLimited):
        issue(use)
    clock.advance(timedelta(hours=1, seconds=1))
    issue(use)  # the hour passed

    for _ in range(ADDRESS_LIMIT_PER_HOUR):
        issue(use, person=uuid4(), ip="h" * 32)
    with pytest.raises(RateLimited):
        issue(use, person=uuid4(), ip="h" * 32)
    issue(use, person=uuid4(), ip="other")


def test_who_may_void_a_code() -> None:
    qrs = FakeQrs()
    use = VisitorQrs(qrs, FakeUnits(), ManualClock(NOW))
    view = issue(use)
    stranger = uuid4()

    with pytest.raises(NotAllowedToVoid):
        use.void(
            COMMUNITY, UNIT, view.qr.id, person_id=stranger, is_titular=False, can_manage=False
        )
    with pytest.raises(QrNotFound):
        use.void(
            COMMUNITY,
            UnitId(uuid4()),
            view.qr.id,
            person_id=PERSON,
            is_titular=True,
            can_manage=True,
        )
    with pytest.raises(QrNotFound):
        use.void(COMMUNITY, UNIT, QrId(uuid4()), person_id=PERSON, is_titular=True, can_manage=True)
    by_issuer = use.void(
        COMMUNITY, UNIT, view.qr.id, person_id=PERSON, is_titular=False, can_manage=False
    )
    assert by_issuer.qr.status is QrStatus.VOID
    again = use.void(COMMUNITY, UNIT, view.qr.id, person_id=None, is_titular=False, can_manage=True)
    assert again.qr.status is QrStatus.VOID  # a second void answers the same


def entries(
    qrs: FakeQrs,
    gates: FakeGates,
    *,
    titular: bool = True,
    clock: ManualClock | None = None,
    events: FakeEvents | None = None,
) -> QrEntries:
    return QrEntries(
        qrs,
        gates,
        FakeUnits(),
        FakeResidency(titular),
        KEYS,
        events or FakeEvents(),
        clock or ManualClock(NOW),
    )


def an_entry_setup(*, titular: bool = True) -> tuple[FakeQrs, GateId, QrEntries, QrView, str]:
    qrs, gates = FakeQrs(), FakeGates()
    gate = Gate(GateId(uuid4()), COMMUNITY, "Main")
    gates.add(gate)
    view = issue(VisitorQrs(qrs, FakeUnits(), ManualClock(NOW)))
    token = QrTokens(KEYS).issue(COMMUNITY, view.qr.id)
    return qrs, gate.id, entries(qrs, gates, titular=titular), view, token


def test_an_entry_names_the_unit_and_the_visitor_and_takes_the_document_once() -> None:
    qrs, gate, use, view, token = an_entry_setup()

    admitted = use.admit(COMMUNITY, gate, token, " 123456 ")

    assert (admitted.tower, admitted.number, admitted.visitor_name) == ("A", "101", "Juan")
    assert KEYS.hash_document("123456") == qrs.documents[view.qr.visitor_id]
    with pytest.raises(EntryRefused) as refused:
        use.admit(COMMUNITY, gate, token, None)
    assert refused.value.reason is Refusal.USED


def test_an_entry_is_refused_when_the_issuer_lost_access_or_the_code_is_unknown() -> None:
    qrs, gate, use, _, token = an_entry_setup(titular=False)

    with pytest.raises(EntryRefused) as refused:
        use.admit(COMMUNITY, gate, token, None)
    assert refused.value.reason is Refusal.ISSUER_LOST_ACCESS
    with pytest.raises(QrNotFound):
        use.admit(COMMUNITY, gate, "nonsense", None)
    with pytest.raises(GateNotFound):
        use.admit(COMMUNITY, GateId(uuid4()), token, None)
    with pytest.raises(InvalidGatehouseInput):
        use.admit(COMMUNITY, gate, token, "1")
    assert qrs.entered == set()  # none of them spent the code


def test_a_void_that_wins_the_race_refuses_the_scan_as_void() -> None:
    qrs, gate, use, _view, token = an_entry_setup()
    original = qrs.claim_entry

    def void_just_before_the_claim(
        community_id: CommunityId, qr_id: QrId, gate_id: GateId, at: datetime
    ) -> bool:
        qrs.void(community_id, qr_id, at, "race")
        return original(community_id, qr_id, gate_id, at)

    qrs.claim_entry = void_just_before_the_claim  # type: ignore[method-assign]  # pyright: ignore[reportAttributeAccessIssue]

    with pytest.raises(EntryRefused) as refused:
        use.admit(COMMUNITY, gate, token, None)
    assert refused.value.reason is Refusal.VOID


def test_gates_have_unique_names() -> None:
    gates = Gates(FakeGates())
    gates.create(COMMUNITY, " Main ")
    with pytest.raises(GateNameTaken):
        gates.create(COMMUNITY, "Main")
    with pytest.raises(InvalidGatehouseInput):
        gates.create(COMMUNITY, " ")
    assert [g.name for g in gates.list(COMMUNITY)] == ["Main"]
