"""Validating an entry with a visitor QR code (M10.1) or a temporary pass (M10.2).

No external call: one indexed read, one check of the issuer's access, one insert of the claim.
"""

from __future__ import annotations

from dataclasses import dataclass

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.gatehouse.application.gate_log import GateEventRepository
from mi_conjunto.gatehouse.application.ports import (
    GateNotFound,
    GateRepository,
    PassRepository,
    QrNotFound,
    QrRepository,
    Residency,
    Units,
)
from mi_conjunto.gatehouse.domain.gate_log import EventKind, Via, new_event
from mi_conjunto.gatehouse.domain.tokens import GatehouseKeys, PassTokens, QrTokens
from mi_conjunto.gatehouse.domain.visit import (
    GateId,
    PassId,
    QrId,
    QrStatus,
    Refusal,
    clean_document,
)
from mi_conjunto.shared.api import Clock, DomainError


class EntryRefused(DomainError):
    def __init__(self, reason: Refusal) -> None:
        super().__init__(reason.value)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Admitted:
    """What the gate sees: where the person goes and their name, never a resident's data."""

    tower: str
    number: str
    visitor_name: str | None


class QrEntries:
    def __init__(
        self,
        qrs: QrRepository,
        gates: GateRepository,
        units: Units,
        residency: Residency,
        keys: GatehouseKeys,
        events: GateEventRepository,
        clock: Clock,
    ) -> None:
        self._events = events
        self._qrs = qrs
        self._gates = gates
        self._units = units
        self._residency = residency
        self._keys = keys
        self._tokens = QrTokens(keys)
        self._clock = clock

    def admit(
        self, community_id: CommunityId, gate_id: GateId, token: str, document: str | None
    ) -> Admitted:
        qr_id = self._tokens.parse(community_id, token)
        view = None if qr_id is None else self._qrs.get(community_id, QrId(qr_id))
        if view is None:
            raise QrNotFound("Code not found")
        if self._gates.get(community_id, gate_id) is None:
            raise GateNotFound("Gate not found")
        clean = None if document is None else clean_document(document)
        qr = view.qr
        now = self._clock.now()
        if (reason := qr.refusal(now)) is not None:
            raise EntryRefused(reason)
        if not self._residency.is_titular(community_id, qr.issued_by, qr.unit_id, now):
            raise EntryRefused(Refusal.ISSUER_LOST_ACCESS)
        if not self._qrs.claim_entry(community_id, qr.id, gate_id, now):
            # Nothing inserted: another scan won, or a void got there first.
            current = self._qrs.get(community_id, qr.id)
            if current is not None and current.qr.status is QrStatus.VOID:
                raise EntryRefused(Refusal.VOID)
            raise EntryRefused(Refusal.USED)
        document_hmac = None if clean is None else self._keys.hash_document(clean)
        if clean is not None and document_hmac is not None:
            self._qrs.take_document(community_id, qr.visitor_id, clean, document_hmac)
        self._events.add(
            new_event(
                community_id,
                gate_id,
                EventKind.ENTRY,
                Via.QR,
                qr.unit_id,
                now,
                visitor_ref=qr.visitor_id,
                document_hmac=document_hmac,
            )
        )
        tower, number = self._units.label(community_id, qr.unit_id)
        return Admitted(tower, number, view.visitor_name)


class PassEntries:
    """A pass admits many entries: nothing is claimed, so two scans at once both get in. It is
    refused when void, outside its window, or when its issuer is no longer an owner or tenant."""

    def __init__(
        self,
        passes: PassRepository,
        gates: GateRepository,
        units: Units,
        residency: Residency,
        keys: GatehouseKeys,
        events: GateEventRepository,
        clock: Clock,
    ) -> None:
        self._events = events
        self._passes = passes
        self._gates = gates
        self._units = units
        self._residency = residency
        self._keys = keys
        self._tokens = PassTokens(keys)
        self._clock = clock

    def admit(
        self, community_id: CommunityId, gate_id: GateId, token: str, document: str | None
    ) -> Admitted:
        pass_id = self._tokens.parse(community_id, token)
        view = None if pass_id is None else self._passes.get(community_id, PassId(pass_id))
        if view is None:
            raise QrNotFound("Pass not found")
        if self._gates.get(community_id, gate_id) is None:
            raise GateNotFound("Gate not found")
        clean = None if document is None else clean_document(document)
        issued = view.temporary_pass
        now = self._clock.now()
        if (reason := issued.refusal(now)) is not None:
            raise EntryRefused(reason)
        if not self._residency.is_titular(community_id, issued.issued_by, issued.unit_id, now):
            raise EntryRefused(Refusal.ISSUER_LOST_ACCESS)
        # Orders a void racing this scan: a void that commits first refuses it, one that comes
        # after waits for this transaction.
        if not self._passes.hold_active(community_id, issued.id):
            raise EntryRefused(Refusal.VOID)
        document_hmac = None if clean is None else self._keys.hash_document(clean)
        if clean is not None and document_hmac is not None:
            self._passes.take_document(community_id, issued.visitor_id, clean, document_hmac)
        self._events.add(
            new_event(
                community_id,
                gate_id,
                EventKind.ENTRY,
                Via.PASS,
                issued.unit_id,
                now,
                visitor_ref=issued.visitor_id,
                document_hmac=document_hmac,
            )
        )
        tower, number = self._units.label(community_id, issued.unit_id)
        return Admitted(tower, number, view.visitor_name)


class GateEntries:
    """Tells a visitor code from a pass by its signature and hands it to the right check."""

    def __init__(self, qrs: QrEntries, passes: PassEntries, keys: GatehouseKeys) -> None:
        self._qrs = qrs
        self._passes = passes
        self._qr_tokens = QrTokens(keys)

    def admit(
        self, community_id: CommunityId, gate_id: GateId, token: str, document: str | None
    ) -> Admitted:
        if self._qr_tokens.parse(community_id, token) is not None:
            return self._qrs.admit(community_id, gate_id, token, document)
        return self._passes.admit(community_id, gate_id, token, document)
