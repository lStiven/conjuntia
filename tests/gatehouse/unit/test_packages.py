"""Packages over fakes: what is stored, who is told, who may take it and the second delivery."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from uuid import UUID, uuid4

import pytest
from tests.gatehouse.unit.test_use_cases import (
    COMMUNITY,
    NOW,
    UNIT,
    FakeEvents,
    FakeGates,
    FakeResidency,
    FakeUnits,
)

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.application.gate_movements import NotAResident
from mi_conjunto.gatehouse.application.packages import Packages
from mi_conjunto.gatehouse.application.ports import (
    AlreadyDelivered,
    GateNotFound,
    PackageNotFound,
    UnitNotFound,
)
from mi_conjunto.gatehouse.domain.gate_log import EventKind, Via
from mi_conjunto.gatehouse.domain.visit import (
    Gate,
    GateId,
    InvalidGatehouseInput,
    Package,
    PackageId,
)
from mi_conjunto.shared.api import ManualClock

STAFF = uuid4()


class FakePackages:
    def __init__(self) -> None:
        self.rows: dict[PackageId, Package] = {}

    def add(self, package: Package) -> None:
        self.rows[package.id] = package

    def get(self, community_id: CommunityId, package_id: PackageId) -> Package | None:
        return self.rows.get(package_id)

    def list_for_unit(
        self, community_id: CommunityId, unit_id: UnitId, limit: int, since: datetime | None = None
    ) -> Sequence[Package]:
        found = [
            p
            for p in self.rows.values()
            if p.unit_id == unit_id and (since is None or p.received_at >= since)
        ]
        return sorted(found, key=lambda p: p.received_at, reverse=True)[:limit]

    def list_pending(self, community_id: CommunityId, limit: int) -> Sequence[Package]:
        return [p for p in self.rows.values() if not p.is_delivered][:limit]

    def deliver(
        self,
        community_id: CommunityId,
        package_id: PackageId,
        person_id: UUID,
        by: UUID,
        at: datetime,
    ) -> bool:
        package = self.rows[package_id]
        if package.is_delivered:
            return False
        self.rows[package_id] = replace(
            package, delivered_at=at, delivered_to=person_id, delivered_by=by
        )
        return True


class FakeNotices:
    def __init__(self) -> None:
        self.sent: list[tuple[UnitId, str]] = []

    def package_arrived(
        self, community_id: CommunityId, unit_id: UnitId, description: str, at: datetime
    ) -> None:
        self.sent.append((unit_id, description))


class Setup:
    def __init__(self, *, resident: bool = True, unit_exists: bool = True) -> None:
        self.packages = FakePackages()
        self.notices = FakeNotices()
        self.events = FakeEvents()
        gates = FakeGates()
        self.gate = Gate(GateId(uuid4()), COMMUNITY, "Main")
        gates.add(self.gate)
        self.use = Packages(
            self.packages,
            gates,
            FakeUnits(exists=unit_exists),
            FakeResidency(resident),
            self.notices,
            self.events,
            ManualClock(NOW),
        )


def test_receiving_stores_the_package_tells_the_unit_and_logs_the_arrival() -> None:
    s = Setup()

    package = s.use.receive(COMMUNITY, s.gate.id, UNIT, "  Caja   de Rappi ", STAFF)

    assert package.description == "Caja de Rappi"
    assert (package.received_by, package.received_at, package.is_delivered) == (STAFF, NOW, False)
    assert s.notices.sent == [(UNIT, "Caja de Rappi")]
    (event,) = s.events.added
    assert (event.kind, event.via, event.unit_id) == (EventKind.PACKAGE, Via.PACKAGE, UNIT)
    assert s.use.list_pending(COMMUNITY, 10) == [package]
    assert s.use.list_for_unit(COMMUNITY, UNIT, 10) == [package]


def test_a_bad_description_gate_or_unit_stores_and_tells_nobody() -> None:
    s = Setup()
    with pytest.raises(InvalidGatehouseInput):
        s.use.receive(COMMUNITY, s.gate.id, UNIT, "   ", STAFF)
    with pytest.raises(InvalidGatehouseInput):
        s.use.receive(COMMUNITY, s.gate.id, UNIT, "x" * 101, STAFF)
    with pytest.raises(GateNotFound):
        s.use.receive(COMMUNITY, GateId(uuid4()), UNIT, "Caja", STAFF)
    missing = Setup(unit_exists=False)
    with pytest.raises(UnitNotFound):
        missing.use.receive(COMMUNITY, missing.gate.id, UNIT, "Caja", STAFF)
    assert s.packages.rows == {} and s.notices.sent == [] and s.events.added == []
    assert missing.notices.sent == []


def test_a_package_is_delivered_once_to_a_person_of_the_unit() -> None:
    s = Setup()
    package = s.use.receive(COMMUNITY, s.gate.id, UNIT, "Caja", STAFF)
    person = uuid4()

    delivered = s.use.deliver(COMMUNITY, package.id, person, STAFF)

    assert (delivered.delivered_to, delivered.delivered_by, delivered.delivered_at) == (
        person,
        STAFF,
        NOW,
    )
    assert s.use.list_pending(COMMUNITY, 10) == []
    # The arrival and the hand-over are two events of the log, both at the gate it was left.
    assert [(e.kind, e.via, e.gate_id) for e in s.events.added] == [
        (EventKind.PACKAGE, Via.PACKAGE, s.gate.id),
        (EventKind.HANDOVER, Via.PACKAGE, s.gate.id),
    ]
    with pytest.raises(AlreadyDelivered):
        s.use.deliver(COMMUNITY, package.id, person, STAFF)
    assert len(s.events.added) == 2  # the refused second delivery logs nothing


def test_an_unknown_package_or_a_stranger_cannot_take_one() -> None:
    s = Setup()
    package = s.use.receive(COMMUNITY, s.gate.id, UNIT, "Caja", STAFF)
    with pytest.raises(PackageNotFound):
        s.use.deliver(COMMUNITY, PackageId(uuid4()), uuid4(), STAFF)
    stranger = Setup(resident=False)
    stranger.packages.rows[package.id] = package
    with pytest.raises(NotAResident):
        stranger.use.deliver(COMMUNITY, package.id, uuid4(), STAFF)
    assert not stranger.packages.rows[package.id].is_delivered
