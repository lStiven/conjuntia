"""The pending gate log and its store in DynamoDB (M10.3): the ports.

The entry's transaction saves the event in Postgres and queues a job with its id
(`SHIP_GATE_EVENT`); the job's handler (adapters) writes it to the store and sets
`delivered_at`.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from typing import Final, Protocol

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.domain.gate_log import GateEvent, GateEventId
from mi_conjunto.gatehouse.domain.visit import GateId

SHIP_GATE_EVENT: Final = "gatehouse.ship_gate_event"


class GateEventRepository(Protocol):
    def add(self, event: GateEvent) -> None:
        """Saves the pending event and queues the job that ships it, in the caller's
        transaction."""
        ...

    def get(self, community_id: CommunityId, event_id: GateEventId) -> GateEvent | None: ...

    def mark_delivered(
        self, community_id: CommunityId, event_id: GateEventId, at: datetime
    ) -> bool:
        """One conditional update: `False` when it was already delivered."""
        ...


class GateLogStore(Protocol):
    """The log in DynamoDB. Every question is a query on a key, never a scan."""

    def put(self, event: GateEvent) -> None:
        """Idempotent: writing the same event again leaves the same items."""
        ...

    def of_unit(
        self, community_id: CommunityId, unit_id: UnitId, limit: int
    ) -> Sequence[GateEvent]:
        """A unit's movements, newest first."""
        ...

    def of_gate(
        self, community_id: CommunityId, gate_id: GateId, day: date, limit: int
    ) -> Sequence[GateEvent]:
        """Everything at one gate on one local day, newest first."""
        ...

    def of_document(
        self, community_id: CommunityId, document_hmac: str, limit: int
    ) -> Sequence[GateEvent]:
        """A person's movements by the HMAC of their document, newest first."""
        ...
