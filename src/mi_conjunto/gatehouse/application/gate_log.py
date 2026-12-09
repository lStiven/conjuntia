"""The pending gate log and its store in DynamoDB (M10.3): the ports.

The entry's transaction saves the event in Postgres and queues a job with its id
(`SHIP_GATE_EVENT`); the job's handler (adapters) writes it to the store and sets
`delivered_at`.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from typing import Final, Protocol
from uuid import UUID

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.domain.gate_log import GateEvent, GateEventId
from mi_conjunto.gatehouse.domain.visit import GateId, VisitorId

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
        """One conditional update: `False` when it was already delivered. It also clears the
        event's `document_hmac`: DynamoDB keeps the only copy, with its own TTL."""
        ...

    def authorised_visitor(
        self, community_id: CommunityId, unit_id: UnitId, document_hmac: str
    ) -> tuple[VisitorId, UUID] | None:
        """The visitor with that document most recently let in by intercom to the unit, and
        the resident who authorised that entry."""
        ...

    def requeue_stale(self, community_id: CommunityId, before: datetime, limit: int) -> int:
        """Queues the shipping job again for events pending since before `before`; how many."""
        ...


class GateLogStore(Protocol):
    """The log in DynamoDB. Every question is a query on a key, never a scan."""

    def put(self, event: GateEvent) -> None:
        """Idempotent: writing the same event again leaves the same items."""
        ...

    def of_unit(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        limit: int,
        since: datetime | None = None,
    ) -> Sequence[GateEvent]:
        """A unit's movements, newest first; with `since`, only those at or after it."""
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
