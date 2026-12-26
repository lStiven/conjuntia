"""Issuing, listing and voiding temporary passes (M10.2)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID, uuid4

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.application.ports import (
    NotAllowedToVoid,
    PassRepository,
    QrNotFound,
    RateLimited,
    TooManyActive,
    UnitNotFound,
    Units,
)
from mi_conjunto.gatehouse.application.short_codes import UnitShortCodes
from mi_conjunto.gatehouse.application.visitor_qrs import (
    ADDRESS_LIMIT_PER_HOUR,
    PERSON_LIMIT_PER_HOUR,
    VOID_REASON,
)
from mi_conjunto.gatehouse.domain.visit import (
    PassId,
    PassView,
    QrStatus,
    TemporaryPass,
    VisitorId,
    check_valid_on,
    clean_name,
    pass_window,
)
from mi_conjunto.shared.api import Clock, local_date


@dataclass(frozen=True, slots=True)
class TemporaryPasses:
    _passes: PassRepository
    _units: Units
    _codes: UnitShortCodes
    _clock: Clock

    def issue(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        person_id: UUID,
        visitor_name: str,
        first_day: date,
        issued_ip: str | None,
    ) -> PassView:
        """Valid from the start of `first_day` for the community's `temporary_pass_days`.
        Takes the unit's lock before counting, so two issues at once never pass the cap."""
        now = self._clock.now()
        name = clean_name(visitor_name)
        check_valid_on(local_date(now), first_day)
        if not self._units.lock(community_id, unit_id):
            raise UnitNotFound("Unit not found")
        _, cap = self._units.caps(community_id)
        if self._passes.count_active(community_id, unit_id, now) >= cap:
            raise TooManyActive(f"The unit already has {cap} active passes")
        since = now - timedelta(hours=1)
        if self._passes.count_issued_by(community_id, person_id, since) >= PERSON_LIMIT_PER_HOUR:
            raise RateLimited("Too many passes issued in the last hour")
        if (
            issued_ip is not None
            and self._passes.count_issued_from(community_id, issued_ip, since)
            >= ADDRESS_LIMIT_PER_HOUR
        ):
            raise RateLimited("Too many passes issued from this address in the last hour")
        days = self._units.pass_days(community_id)
        valid_from, valid_until = pass_window(first_day, days)
        issued = TemporaryPass(
            id=PassId(self._codes.new_id(community_id, unit_id)),
            community_id=community_id,
            unit_id=unit_id,
            visitor_id=VisitorId(uuid4()),
            issued_by=person_id,
            valid_from=valid_from,
            valid_until=valid_until,
            days=days,
            status=QrStatus.ACTIVE,
            issued_at=now,
        )
        self._passes.add(issued, name, issued_ip)
        return PassView(issued, name)

    def list(self, community_id: CommunityId, unit_id: UnitId) -> Sequence[PassView]:
        return self._passes.list_for_unit(community_id, unit_id)

    def void(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        pass_id: PassId,
        *,
        person_id: UUID | None,
        is_titular: bool,
        can_manage: bool,
    ) -> PassView:
        """The issuer, any owner or tenant of the unit, or `units.manage`; a second void
        answers the same."""
        view = self._passes.get(community_id, pass_id)
        if view is None or view.temporary_pass.unit_id != unit_id:
            raise QrNotFound("Pass not found")
        if not (is_titular or can_manage or view.temporary_pass.issued_by == person_id):
            raise NotAllowedToVoid(
                "Only the issuer, the unit's owners or tenants and staff can void"
            )
        self._passes.void(community_id, pass_id, self._clock.now(), VOID_REASON)
        current = self._passes.get(community_id, pass_id)
        if current is None:  # pragma: no cover - the row was just read
            raise QrNotFound("Pass not found")
        return current
