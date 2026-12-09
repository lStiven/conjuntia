"""Packages left at the gate (M10.4).

Registering one stores it, queues a notification to the unit's owners and tenants and writes the
gate log event, all in the caller's transaction: the email itself goes out through the queue,
never inside the request. Handing it over is one conditional update, so two simultaneous
deliveries have one winner.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID, uuid4

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.application.gate_log import GateEventRepository
from mi_conjunto.gatehouse.application.gate_movements import NotAResident
from mi_conjunto.gatehouse.application.ports import (
    AlreadyDelivered,
    GateNotFound,
    GateRepository,
    Notices,
    PackageNotFound,
    PackageRepository,
    Residency,
    UnitNotFound,
    Units,
)
from mi_conjunto.gatehouse.domain.gate_log import EventKind, Via, new_event
from mi_conjunto.gatehouse.domain.visit import GateId, Package, PackageId, clean_description
from mi_conjunto.shared.api import Clock


class Packages:
    def __init__(
        self,
        packages: PackageRepository,
        gates: GateRepository,
        units: Units,
        residency: Residency,
        notices: Notices,
        events: GateEventRepository,
        clock: Clock,
    ) -> None:
        self._packages = packages
        self._gates = gates
        self._units = units
        self._residency = residency
        self._notices = notices
        self._events = events
        self._clock = clock

    def receive(
        self,
        community_id: CommunityId,
        gate_id: GateId,
        unit_id: UnitId,
        description: str,
        received_by: UUID,
    ) -> Package:
        text = clean_description(description)
        if self._gates.get(community_id, gate_id) is None:
            raise GateNotFound("Gate not found")
        if not self._units.label(community_id, unit_id)[1]:
            raise UnitNotFound("Unit not found")
        now = self._clock.now()
        package = Package(
            id=PackageId(uuid4()),
            community_id=community_id,
            unit_id=unit_id,
            gate_id=gate_id,
            description=text,
            received_by=received_by,
            received_at=now,
        )
        self._packages.add(package)
        self._events.add(
            new_event(community_id, gate_id, EventKind.PACKAGE, Via.PACKAGE, unit_id, now)
        )
        self._notices.package_arrived(community_id, unit_id, text, now)
        return package

    def deliver(
        self,
        community_id: CommunityId,
        package_id: PackageId,
        person_id: UUID,
        delivered_by: UUID,
    ) -> Package:
        """Hands the package to a person related to its unit. A second delivery is refused."""
        package = self._packages.get(community_id, package_id)
        if package is None:
            raise PackageNotFound("Package not found")
        now = self._clock.now()
        if not self._residency.has_access(community_id, person_id, package.unit_id, now):
            raise NotAResident("The person has no relation with the unit")
        if not self._packages.deliver(community_id, package_id, person_id, delivered_by, now):
            raise AlreadyDelivered("The package was already delivered")
        current = self._packages.get(community_id, package_id)
        if current is None:  # pragma: no cover - the row was just read
            raise PackageNotFound("Package not found")
        # The hand-over is logged too, under the gate where the package was left.
        self._events.add(
            new_event(
                community_id, package.gate_id, EventKind.HANDOVER, Via.PACKAGE, package.unit_id, now
            )
        )
        return current

    def list_for_unit(
        self, community_id: CommunityId, unit_id: UnitId, limit: int, since: datetime | None = None
    ) -> Sequence[Package]:
        return self._packages.list_for_unit(community_id, unit_id, limit, since)

    def list_pending(self, community_id: CommunityId, limit: int) -> Sequence[Package]:
        return self._packages.list_pending(community_id, limit)
