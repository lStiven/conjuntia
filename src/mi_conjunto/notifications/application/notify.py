"""Ask for a notification: its text once, then one queued job per recipient, all in the
caller's transaction.

Nothing is sent inside the request. One job per recipient and channel (approved 2026-11-22):
each send is retried on its own, its job id is the provider's idempotency key, and an
interrupted notice resumes where it stopped. The text is stored once per notification
(approved 2026-11-22), never copied into each job.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, Protocol
from uuid import UUID, uuid4

from mi_conjunto.notifications.domain.notification import InvalidMessage, Message
from mi_conjunto.shared.api import Clock

# Recipients are queued this far apart, so the queue (ordered by `run_after`) sends them in
# the order given: a notice of meeting goes out in unit order.
ORDER_STEP: Final = timedelta(microseconds=1)


@dataclass(frozen=True, slots=True)
class EmailJob:
    community_id: UUID
    notification_id: UUID
    account_id: UUID


class NotificationStore(Protocol):
    def save(
        self, community_id: UUID, notification_id: UUID, message: Message, now: datetime
    ) -> None:
        """Keep the text in the caller's transaction, inside the community."""
        ...


class EmailQueue(Protocol):
    def enqueue(self, job: EmailJob, *, now: datetime, run_after: datetime) -> UUID:
        """Save the job in the caller's transaction; it runs once `run_after` passes."""
        ...


class Notify:
    def __init__(
        self,
        store: NotificationStore,
        queue: EmailQueue,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._store = store
        self._queue = queue
        self._clock = clock
        self._new_id = new_id

    def __call__(self, community_id: UUID, recipients: Sequence[UUID], message: Message) -> UUID:
        """Queue `message` for each recipient, in order, once each; return the notification id."""
        unique = list(dict.fromkeys(recipients))  # nobody receives the same notification twice
        if not unique:
            raise InvalidMessage("A notification needs at least one recipient")
        notification_id = self._new_id()
        now = self._clock.now()
        self._store.save(community_id, notification_id, message, now)
        for position, account_id in enumerate(unique):
            self._queue.enqueue(
                EmailJob(community_id, notification_id, account_id),
                now=now,
                run_after=now + position * ORDER_STEP,
            )
        return notification_id
