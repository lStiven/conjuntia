"""The job that ships one gate event to DynamoDB (M10.3)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Final
from uuid import UUID

from sqlalchemy.orm import Session

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.gatehouse.application.gate_log import GateEventRepository, GateLogStore
from mi_conjunto.gatehouse.domain.gate_log import GateEventId
from mi_conjunto.shared.api import Clock, Job, PermanentJobError

EVENT_NOT_FOUND: Final = "The gate event does not exist."


class ShipGateEventHandler:
    """`JobHandler` of `SHIP_GATE_EVENT`. The payload carries only the event's id. The store
    write is idempotent, so a retry after a lost commit leaves one item per question."""

    def __init__(
        self,
        repository: Callable[[Session], GateEventRepository],
        store: GateLogStore,
        clock: Clock,
    ) -> None:
        self._repository = repository
        self._store = store
        self._clock = clock

    def __call__(self, session: Session, job: Job) -> None:
        raw = job.payload.get("event_id")
        if job.community_id is None or not isinstance(raw, str):
            raise PermanentJobError(EVENT_NOT_FOUND)
        try:
            event_id = GateEventId(UUID(raw))
        except ValueError as error:
            raise PermanentJobError(EVENT_NOT_FOUND) from error
        repository = self._repository(session)
        community_id = CommunityId(job.community_id)
        event = repository.get(community_id, event_id)
        if event is None:
            raise PermanentJobError(EVENT_NOT_FOUND)
        if event.delivered_at is not None:
            return  # a retry after the commit was lost: nothing left to do
        self._store.put(event)
        repository.mark_delivered(community_id, event.id, self._clock.now())
