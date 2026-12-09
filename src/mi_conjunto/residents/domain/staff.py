"""How many staff a community may register (author, 2026-12-09): at most 20 within the last
hour, a sliding window like the login's. Each registration holds a place for exactly one hour;
when all 20 are held, the next one may go when the oldest of them turns one hour old."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Final

from mi_conjunto.shared.api import DomainError

STAFF_PER_HOUR: Final = 20
STAFF_WINDOW: Final = timedelta(hours=1)


class StaffLimitReached(DomainError):
    """The community registered its 20 staff of the last hour; `wait` until a place frees."""

    def __init__(self, wait: timedelta) -> None:
        super().__init__("Too many staff registered in the last hour")
        self.wait = wait


def staff_wait(recent: Iterable[datetime], now: datetime) -> timedelta | None:
    """`None` when a registration fits now; otherwise how long until one place frees.

    `recent`: the instants of the community's staff registrations, any order (those older
    than the window are ignored)."""
    inside = sorted(at for at in recent if at > now - STAFF_WINDOW)
    if len(inside) < STAFF_PER_HOUR:
        return None
    # The registration whose hour must pass so that only 19 stay inside the window.
    return inside[len(inside) - STAFF_PER_HOUR] + STAFF_WINDOW - now
