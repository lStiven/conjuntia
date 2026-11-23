"""Each provider's per-second limit, held by reserving a send slot (approved 2026-11-22).

A provider allows at most `per_second` sends per second. Slots are reserved at 90 % of that
limit (approved 2026-11-22), so a send that reaches the provider a little after its slot (a
late wake-up, network jitter) does not trip the provider's own count: any `per_second + 1`
consecutive slots span about 1.11 seconds. The reservation itself lives in PostgreSQL (one row
per provider), so it holds across concurrent workers; this module only says what a slot means.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction
from typing import Final

# Share of the provider's limit that slots use.
RESERVED_SHARE: Final = Fraction(9, 10)
# A send whose slot is at most this far away waits for it inside the job; a later one is
# postponed through the queue (and that costs an attempt).
MAX_WAIT: Final = timedelta(seconds=2)


@dataclass(frozen=True, slots=True)
class SendRate:
    per_second: int  # the provider's limit

    def __post_init__(self) -> None:
        if self.per_second < 1:
            raise ValueError("A provider allows at least one send per second")

    @property
    def interval(self) -> timedelta:
        """Time between two slots: one over 90 % of the limit."""
        share = RESERVED_SHARE * self.per_second
        return timedelta(seconds=1) * share.denominator / share.numerator


@dataclass(frozen=True, slots=True)
class WaitFor:
    delay: timedelta


@dataclass(frozen=True, slots=True)
class Postpone:
    delay: timedelta


def before_sending(slot: datetime, now: datetime) -> WaitFor | Postpone:
    """What to do with a reserved slot: wait for it here, or give the queue the job back."""
    delay = max(slot - now, timedelta(0))
    return WaitFor(delay) if delay <= MAX_WAIT else Postpone(delay)
