"""The recurring job that queues the pending gate log again (M10.3 known gap, closed 2026-12-09).

An event whose shipping job failed for good (the retries ran out during a long DynamoDB outage)
keeps `delivered_at IS NULL` and never reaches the queries. This global job (the M7 mechanism,
like residents' expiry job) runs every few minutes: it queues its successor first, then visits
every community inside its own context and queues the shipping job again for the events pending
for longer than the first jobs' retries last. The shipping job is idempotent, so an event whose
first job is still running is shipped once and the duplicate finds it delivered.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Final

from sqlalchemy.orm import Session

from mi_conjunto.communities.api import CommunityId, community_ids
from mi_conjunto.gatehouse.adapters.postgres_repositories import PostgresGateEventRepository
from mi_conjunto.shared.api import Clock, Job, enqueue_job, in_community

REQUEUE_STALE_EVENTS: Final = "gatehouse.requeue_stale_events"
INTERVAL: Final = timedelta(minutes=5)
# Longer than the shipping job's five attempts (about 15 minutes).
STALE_AFTER: Final = timedelta(minutes=30)
PER_COMMUNITY: Final = 200


class RequeueStaleEventsHandler:
    """The `JobHandler` of `REQUEUE_STALE_EVENTS`. A failure rolls back with the successor and
    is retried; nothing is lost because the events stay pending."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def __call__(self, session: Session, job: Job) -> None:
        now = self._clock.now()
        enqueue_job(
            session,
            community_id=None,
            kind=REQUEUE_STALE_EVENTS,
            payload={},
            now=now,
            run_after=now + INTERVAL,
        )
        events = PostgresGateEventRepository(session, self._clock)
        for community_id in community_ids(session):
            with in_community(session, community_id):
                events.requeue_stale(CommunityId(community_id), now - STALE_AFTER, PER_COMMUNITY)
