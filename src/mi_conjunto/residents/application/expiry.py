"""Use case: announce what ended and what is about to end in one community.

Run by the recurring expiry job, which visits each community inside its context. Enforcement
never waits for it: the request-time queries already refuse a relation past its `valid_until`.
This only tells the modules that hold passes and reservations (`TenancyEnded`) and asks the
owners to confirm a renewal (`LeaseEnding`, 90 days ahead; approved 2026-12-04).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Final

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.application.ports import Expiry
from mi_conjunto.residents.domain.change_log import LeaseEnding, TenancyEnded
from mi_conjunto.shared.api import Clock, EventPublisher

NOTICE: Final = timedelta(days=90)
# Per community and run: a backlog is drained over the next runs (one a minute), and a run
# never holds one community's rows for long.
BATCH: Final = 200


class AnnounceExpiry:
    def __init__(self, expiry: Expiry, events: EventPublisher, clock: Clock) -> None:
        self._expiry = expiry
        self._events = events
        self._clock = clock

    def __call__(self, community_id: CommunityId) -> int:
        """Publishes what is due; returns how many events it published."""
        now = self._clock.now()
        published = 0
        for ended in self._expiry.claim_ended(community_id, now, BATCH):
            # A household member of an owner ends with its sponsor's removal, which
            # `OwnerRemoved` announces; only a tenancy's own household follows it here.
            if ended.follows_tenancy:
                self._events.publish(
                    TenancyEnded(community_id, ended.unit_id, ended.person_id, ended.ended_at)
                )
                published += 1
        for notice in self._expiry.claim_due_notices(community_id, now, NOTICE, BATCH):
            self._events.publish(
                LeaseEnding(
                    community_id,
                    notice.unit_id,
                    notice.tenant_id,
                    notice.owner_ids,
                    notice.ends_at,
                    notice.not_renewing,
                )
            )
            published += 1
        return published
