"""Entries and exits that need no visitor code, and every exit (M10.3).

- A household member (any person with a relation to the unit) enters without authorisation:
  the relation is checked at request time. Leaving needs no relation: a person must always be
  able to leave, even when their lease ended while they were inside (author, 2026-12-09).
- An entry authorised by intercom: the gate staff types the unit, the visitor's name and
  document and which owner or tenant of the unit authorised it (author, 2026-12-09: a
  household member or a minor never authorises); the visitor is stored like any other. The
  visitor leaves by typing the same document: the exit is logged against the same visitor.
- An exit with a visitor code or pass: allowed whatever the code's state (a person must always
  be able to leave), but a visitor code must have let someone in first.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID, uuid4

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.application.entries import Admitted, EntryRefused
from mi_conjunto.gatehouse.application.gate_log import GateEventRepository
from mi_conjunto.gatehouse.application.ports import (
    GateNotFound,
    GateRepository,
    PassRepository,
    QrNotFound,
    QrRepository,
    Residency,
    UnitNotFound,
    Units,
    Visitors,
)
from mi_conjunto.gatehouse.domain.gate_log import EventKind, GateEvent, Via, new_event
from mi_conjunto.gatehouse.domain.tokens import GatehouseKeys, PassTokens, QrTokens
from mi_conjunto.gatehouse.domain.visit import (
    GateId,
    InvalidGatehouseInput,
    PassId,
    QrId,
    Refusal,
    VisitorId,
    clean_document,
    clean_name,
)
from mi_conjunto.shared.api import Clock, DomainError


class NotAResident(DomainError):
    """The person is not related to the unit: nobody can enter or authorise in its name."""


@dataclass(frozen=True, slots=True)
class Left:
    tower: str
    number: str


class GateMovements:
    def __init__(
        self,
        gates: GateRepository,
        units: Units,
        residency: Residency,
        visitors: Visitors,
        qrs: QrRepository,
        passes: PassRepository,
        keys: GatehouseKeys,
        events: GateEventRepository,
        clock: Clock,
    ) -> None:
        self._gates = gates
        self._units = units
        self._residency = residency
        self._visitors = visitors
        self._qrs = qrs
        self._passes = passes
        self._keys = keys
        self._qr_tokens = QrTokens(keys)
        self._pass_tokens = PassTokens(keys)
        self._events = events
        self._clock = clock

    def _gate(self, community_id: CommunityId, gate_id: GateId) -> None:
        if self._gates.get(community_id, gate_id) is None:
            raise GateNotFound("Gate not found")

    def _unit(self, community_id: CommunityId, unit_id: UnitId) -> tuple[str, str]:
        tower, number = self._units.label(community_id, unit_id)
        if not number:
            raise UnitNotFound("Unit not found")
        return tower, number

    def household(
        self,
        community_id: CommunityId,
        gate_id: GateId,
        unit_id: UnitId,
        person_id: UUID,
        kind: EventKind,
    ) -> Admitted | Left:
        """A person of the unit comes in or goes out."""
        self._gate(community_id, gate_id)
        tower, number = self._unit(community_id, unit_id)
        now = self._clock.now()
        if kind is EventKind.ENTRY and not self._residency.has_access(
            community_id, person_id, unit_id, now
        ):
            raise NotAResident("The person has no relation with the unit")
        self._events.add(new_event(community_id, gate_id, kind, Via.HOUSEHOLD, unit_id, now))
        return Admitted(tower, number, None) if kind is EventKind.ENTRY else Left(tower, number)

    def authorised(
        self,
        community_id: CommunityId,
        gate_id: GateId,
        unit_id: UnitId,
        visitor_name: str,
        document: str,
        authorised_by: UUID,
    ) -> Admitted:
        """An entry with no code, authorised by intercom by a resident of the unit."""
        self._gate(community_id, gate_id)
        name = clean_name(visitor_name)
        clean = clean_document(document)
        tower, number = self._unit(community_id, unit_id)
        now = self._clock.now()
        if not self._residency.is_titular(community_id, authorised_by, unit_id, now):
            raise NotAResident("Only an owner or tenant of the unit can authorise an entry")
        document_hmac = self._keys.hash_document(clean)
        visitor = VisitorId(uuid4())
        self._visitors.add(community_id, visitor, name, clean, document_hmac)
        event: GateEvent = new_event(
            community_id,
            gate_id,
            EventKind.ENTRY,
            Via.AUTHORIZED,
            unit_id,
            now,
            visitor_ref=visitor,
            document_hmac=document_hmac,
            authorised_by=authorised_by,
        )
        self._events.add(event)
        return Admitted(tower, number, name)

    def exit_authorised(
        self, community_id: CommunityId, gate_id: GateId, unit_id: UnitId, document: str
    ) -> Left:
        """A visitor let in by intercom leaves: found by the unit and the document they typed."""
        self._gate(community_id, gate_id)
        clean = clean_document(document)
        tower, number = self._unit(community_id, unit_id)
        document_hmac = self._keys.hash_document(clean)
        found = self._events.authorised_visitor(community_id, unit_id, document_hmac)
        if found is None:
            raise EntryRefused(Refusal.NOT_INSIDE)
        visitor, authorised_by = found
        self._events.add(
            new_event(
                community_id,
                gate_id,
                EventKind.EXIT,
                Via.AUTHORIZED,
                unit_id,
                self._clock.now(),
                visitor_ref=visitor,
                document_hmac=document_hmac,
                authorised_by=authorised_by,
            )
        )
        return Left(tower, number)

    def exit_with_token(
        self, community_id: CommunityId, gate_id: GateId, token: str, document: str | None
    ) -> Left:
        """A visitor leaves with their code or pass, whatever its state."""
        self._gate(community_id, gate_id)
        clean = None if document is None else clean_document(document)
        now = self._clock.now()
        qr_id = self._qr_tokens.parse(community_id, token)
        if qr_id is not None:
            view = self._qrs.get(community_id, QrId(qr_id))
            if view is None:
                raise QrNotFound("Code not found")
            if not self._qrs.has_entered(community_id, view.qr.id):
                raise EntryRefused(Refusal.NOT_INSIDE)
            unit_id, visitor = view.qr.unit_id, view.qr.visitor_id
            via = Via.QR
            known = self._qrs.document_hmac_of(community_id, visitor)
        else:
            pass_id = self._pass_tokens.parse(community_id, token)
            found = None if pass_id is None else self._passes.get(community_id, PassId(pass_id))
            if found is None:
                raise QrNotFound("Code not found")
            unit_id, visitor = found.temporary_pass.unit_id, found.temporary_pass.visitor_id
            via = Via.PASS
            known = self._passes.document_hmac_of(community_id, visitor)
        document_hmac = None if clean is None else self._keys.hash_document(clean)
        if document_hmac is not None and known is not None and document_hmac != known:
            # The exit would be indexed under another person's document.
            raise InvalidGatehouseInput("The document does not match the visitor's")
        self._events.add(
            new_event(
                community_id,
                gate_id,
                EventKind.EXIT,
                via,
                unit_id,
                now,
                visitor_ref=visitor,
                document_hmac=document_hmac,
            )
        )
        return Left(*self._units.label(community_id, unit_id))
