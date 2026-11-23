"""A simulated email provider that misbehaves like a real one (module CLAUDE.md):

- it limits sends per second and answers "throttled" with a `Retry-After` beyond that;
- it sometimes accepts a send and never delivers it (`loses`);
- it honours an idempotency key: a repeated key is accepted again but not sent again.

It keeps everything in memory, behind a lock, so it is shared by the threads of one process.
No real provider is wired yet (approved 2026-11-22: simulated now, real later).
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from mi_conjunto.notifications.domain.notification import ProviderRejected, ProviderThrottled

WINDOW = timedelta(seconds=1)


@dataclass(frozen=True, slots=True)
class SentEmail:
    idempotency_key: UUID
    to: str
    subject: str
    body: str
    accepted_at: datetime
    delivered: bool


class SimulatedEmailProvider:
    name = "simulated-email"

    def __init__(
        self,
        *,
        per_second: int,
        now: Callable[[], datetime],
        loses: Callable[[UUID], bool] = lambda _key: False,
    ) -> None:
        self._per_second = per_second
        self._now = now
        self._loses = loses
        self._lock = threading.Lock()
        self._recent: deque[datetime] = deque()
        self._seen: set[UUID] = set()  # the idempotency index
        self._sent: list[SentEmail] = []  # every real send, append-only: what tests count

    def send(self, *, idempotency_key: UUID, to: str, subject: str, body: str) -> None:
        local, at, domain = to.rpartition("@")
        if not (local and at and "." in domain):
            raise ProviderRejected("The provider rejected the address as invalid.")
        with self._lock:
            if idempotency_key in self._seen:
                return  # already accepted under this key: never sent twice
            now = self._now()
            while self._recent and now - self._recent[0] >= WINDOW:
                self._recent.popleft()
            if len(self._recent) >= self._per_second:
                raise ProviderThrottled(self._recent[0] + WINDOW - now)
            self._recent.append(now)
            self._seen.add(idempotency_key)
            self._sent.append(
                SentEmail(idempotency_key, to, subject, body, now, not self._loses(idempotency_key))
            )

    def accepted(self) -> list[SentEmail]:
        """Every send really made, in order; a repeated key never adds one."""
        with self._lock:
            return list(self._sent)

    def delivered_to(self, address: str) -> int:
        with self._lock:
            return sum(1 for e in self._sent if e.to == address and e.delivered)
