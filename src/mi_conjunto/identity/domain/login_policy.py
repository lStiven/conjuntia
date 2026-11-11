"""Rate limit on login (module rule): per account and per IP, over a sliding window.

Only failed attempts count. The per-IP limit is higher because several residents
of one community can share the building's network.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Final

WINDOW: Final = timedelta(minutes=15)
MAX_FAILURES_PER_EMAIL: Final = 5
MAX_FAILURES_PER_IP: Final = 20


@dataclass(frozen=True, slots=True)
class RecentFailures:
    """Failed logins inside the window, for the email being tried and for the caller's IP."""

    by_email: int
    by_ip: int

    @property
    def blocked(self) -> bool:
        return self.by_email >= MAX_FAILURES_PER_EMAIL or self.by_ip >= MAX_FAILURES_PER_IP
