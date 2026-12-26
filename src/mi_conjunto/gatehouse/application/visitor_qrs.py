"""Issuing, listing and voiding visitor QR codes (M10.1)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final
from uuid import UUID, uuid4

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.application.ports import (
    NotAllowedToVoid,
    QrNotFound,
    QrRepository,
    RateLimited,
    TooManyActive,
    UnitNotFound,
    Units,
)
from mi_conjunto.gatehouse.application.short_codes import UnitShortCodes
from mi_conjunto.gatehouse.domain.visit import (
    QrId,
    QrStatus,
    QrView,
    VisitorId,
    VisitQr,
    check_valid_on,
    clean_name,
)
from mi_conjunto.shared.api import Clock, local_date

PERSON_LIMIT_PER_HOUR: Final = 20
ADDRESS_LIMIT_PER_HOUR: Final = 60
VOID_REASON: Final = "voided by a resident"


@dataclass(frozen=True, slots=True)
class VisitorQrs:
    _qrs: QrRepository
    _units: Units
    _codes: UnitShortCodes
    _clock: Clock

    def issue(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        person_id: UUID,
        visitor_name: str,
        valid_on: date,
        issued_ip: str | None,
    ) -> QrView:
        """Takes the unit's lock before counting, so two issues at once never pass the cap.
        The rate limits are counted over what was written; they are not an invariant."""
        now = self._clock.now()
        today = local_date(now)
        name = clean_name(visitor_name)
        check_valid_on(today, valid_on)
        if not self._units.lock(community_id, unit_id):
            raise UnitNotFound("Unit not found")
        cap, _ = self._units.caps(community_id)
        if self._qrs.count_active(community_id, unit_id, today) >= cap:
            raise TooManyActive(f"The unit already has {cap} active visitor codes")
        since = now - timedelta(hours=1)
        if self._qrs.count_issued_by(community_id, person_id, since) >= PERSON_LIMIT_PER_HOUR:
            raise RateLimited("Too many codes issued in the last hour")
        if (
            issued_ip is not None
            and self._qrs.count_issued_from(community_id, issued_ip, since)
            >= ADDRESS_LIMIT_PER_HOUR
        ):
            raise RateLimited("Too many codes issued from this address in the last hour")
        qr = VisitQr(
            id=QrId(self._codes.new_id(community_id, unit_id)),
            community_id=community_id,
            unit_id=unit_id,
            visitor_id=VisitorId(uuid4()),
            issued_by=person_id,
            valid_on=valid_on,
            status=QrStatus.ACTIVE,
            issued_at=now,
        )
        self._qrs.add(qr, name, issued_ip)
        return QrView(qr, name)

    def list(self, community_id: CommunityId, unit_id: UnitId) -> Sequence[QrView]:
        return self._qrs.list_for_unit(community_id, unit_id)

    def void(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        qr_id: QrId,
        *,
        person_id: UUID | None,
        is_titular: bool,
        can_manage: bool,
    ) -> QrView:
        """The issuer, any owner or tenant of the unit, or `units.manage`. Voiding a code
        already void answers the same, so a retry is harmless."""
        view = self._qrs.get(community_id, qr_id)
        if view is None or view.qr.unit_id != unit_id:
            raise QrNotFound("Code not found")
        if not (is_titular or can_manage or view.qr.issued_by == person_id):
            raise NotAllowedToVoid(
                "Only the issuer, the unit's owners or tenants and staff can void"
            )
        self._qrs.void(community_id, qr_id, self._clock.now(), VOID_REASON)
        current = self._qrs.get(community_id, qr_id)
        if current is None:  # pragma: no cover - the row was just read
            raise QrNotFound("Code not found")
        return current
