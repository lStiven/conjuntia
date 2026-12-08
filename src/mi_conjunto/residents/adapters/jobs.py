"""The expiry job of residents on the `shared` queue.

A recurring global job (the M7 mechanism; approved 2026-12-04): each run queues its successor
first, in the same transaction, then visits every community inside its own context and
announces what ended (`TenancyEnded`) and what is about to end (`LeaseEnding`). It runs every
minute, so a reaction is at most one tick late; enforcement never waits for it.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Final

from sqlalchemy.orm import Session

from mi_conjunto.communities.api import CommunityId, community_ids
from mi_conjunto.residents.adapters.postgres_repositories import PostgresExpiry
from mi_conjunto.residents.application.expiry import AnnounceExpiry
from mi_conjunto.shared.api import Clock, EventPublisher, Job, enqueue_job, in_community

ANNOUNCE_EXPIRY: Final = "residents.announce_expiry"
INTERVAL: Final = timedelta(minutes=1)


class AnnounceExpiryHandler:
    """The `JobHandler` of `ANNOUNCE_EXPIRY`. A community whose announcement fails fails the
    whole run, which rolls back with its successor and is retried; claims are marked in the
    same transaction as their events, so nothing is announced half way."""

    def __init__(self, publisher: Callable[[Session], EventPublisher], clock: Clock) -> None:
        """`publisher`: the event bus's `publisher`, which binds a session."""
        self._publisher = publisher
        self._clock = clock

    def __call__(self, session: Session, job: Job) -> None:
        now = self._clock.now()
        enqueue_job(
            session,
            community_id=None,
            kind=ANNOUNCE_EXPIRY,
            payload={},
            now=now,
            run_after=now + INTERVAL,
        )
        announce = AnnounceExpiry(PostgresExpiry(session), self._publisher(session), self._clock)
        for community_id in community_ids(session):
            with in_community(session, community_id):
                announce(CommunityId(community_id))
