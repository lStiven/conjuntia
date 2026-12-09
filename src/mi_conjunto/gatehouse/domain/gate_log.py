"""The gate log's events (M10.3). Pure: no clock, no I/O.

An event is one entry or exit. It is written once and never edited; `visitor_ref` is the opaque
id of a visitor row, never a name or a document, so erasing a person (M10.5) never edits the log.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final, NewType
from uuid import UUID, uuid4

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.domain.visit import GateId

GateEventId = NewType("GateEventId", UUID)

RETENTION: Final = timedelta(days=365)


class EventKind(StrEnum):
    ENTRY = "entry"
    EXIT = "exit"
    PACKAGE = "package"  # a package received at the gate
    HANDOVER = "handover"  # a package handed to a person of the unit


class Via(StrEnum):
    """How the person came in or went out."""

    QR = "qr"
    PASS = "pass"
    AUTHORIZED = "authorized"  # no code: authorised by intercom by a resident of the unit
    HOUSEHOLD = "household"  # a person of the unit, without authorisation
    PACKAGE = "package"


@dataclass(frozen=True, slots=True)
class GateEvent:
    id: GateEventId
    community_id: CommunityId
    gate_id: GateId
    kind: EventKind
    via: Via
    unit_id: UnitId
    occurred_at: datetime
    visitor_ref: UUID | None = None
    # The identity document typed at the gate, as an HMAC (never the document).
    document_hmac: str | None = None
    # The resident who authorised an entry by intercom (an opaque person id).
    authorised_by: UUID | None = None
    delivered_at: datetime | None = None

    @property
    def expires_at(self) -> datetime:
        """When DynamoDB deletes it: a year after it happened."""
        return self.occurred_at + RETENTION


def new_event(
    community_id: CommunityId,
    gate_id: GateId,
    kind: EventKind,
    via: Via,
    unit_id: UnitId,
    occurred_at: datetime,
    *,
    visitor_ref: UUID | None = None,
    document_hmac: str | None = None,
    authorised_by: UUID | None = None,
) -> GateEvent:
    return GateEvent(
        id=GateEventId(uuid4()),
        community_id=community_id,
        gate_id=gate_id,
        kind=kind,
        via=via,
        unit_id=unit_id,
        occurred_at=occurred_at,
        visitor_ref=visitor_ref,
        document_hmac=document_hmac,
        authorised_by=authorised_by,
    )
