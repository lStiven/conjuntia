"""Rules of the job queue: how many attempts, how long between them, and when to give up.

Approved 2026-11-22 (supersedes the Fibonacci backoff): at most 5 attempts; between them a
capped exponential delay (base 1 minute, factor 2, cap 30 minutes) with ±20 % jitter, so
about 1, 2, 4 and 8 minutes. A provider's `Retry-After` is respected within the formula's
delay and its 30-minute cap (approved 2026-11-22). A permanent
error fails the job at once. After the last attempt the job stays failed with its error.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

MAX_ATTEMPTS: Final = 5
BASE_DELAY: Final = timedelta(minutes=1)
MAX_DELAY: Final = timedelta(minutes=30)
JITTER: Final = 0.2
# A claimed job is hidden from other claims for this long. The job's row stays locked by the
# transaction that runs it, so this only matters when that process dies before it locks the
# row or before it finishes: the job reappears once the lease ends. Longer than the time budget
# of a call plus the timeout of any external call a handler makes.
LEASE: Final = timedelta(minutes=5)
ERROR_MAX_LENGTH: Final = 500


class PermanentJobError(Exception):
    """Retrying cannot help (e.g. an invalid address): the job fails at once.

    The message is stored with the job, so it must carry no secret or personal data.
    """


class RetryJobLater(Exception):
    """The provider asked to wait (`Retry-After`): kept between the formula and its cap."""

    def __init__(self, after: timedelta, message: str = "") -> None:
        if after < timedelta(0):
            raise ValueError("A retry cannot be in the past.")
        super().__init__(message or f"retry after {after}")
        self.after = after


@dataclass(frozen=True, slots=True)
class ClaimedJob:
    """A job a worker took, before it runs. `attempt` counts this one (1 for the first)."""

    id: UUID
    community_id: UUID | None  # None: a global job (no community)
    attempt: int


@dataclass(frozen=True, slots=True)
class RetryAt:
    when: datetime
    error: str


@dataclass(frozen=True, slots=True)
class FailForGood:
    error: str


type AfterFailure = RetryAt | FailForGood


def retry_delay(attempt: int, jitter: float) -> timedelta:
    """Wait after failed attempt number `attempt` (1-based); `jitter` is a draw in [-1, 1]."""
    if attempt < 1:
        raise ValueError("Attempts are counted from 1.")
    if not -1 <= jitter <= 1:
        raise ValueError("The jitter draw must be between -1 and 1.")
    delay = min(BASE_DELAY * (1 << (attempt - 1)), MAX_DELAY)
    return delay * (1 + JITTER * jitter)


def after_failure(attempt: int, error: Exception, *, now: datetime, jitter: float) -> AfterFailure:
    """What happens to a job whose attempt number `attempt` raised `error`."""
    match error:
        case PermanentJobError():
            return FailForGood(describe(error))
        case _ if attempt >= MAX_ATTEMPTS:
            return FailForGood(describe(error))
        case RetryJobLater(after=after):
            # Approved 2026-11-22: never sooner than the formula, never later than its cap, so a
            # provider can neither burn the attempts nor park a job for days.
            delay = min(max(after, retry_delay(attempt, jitter)), MAX_DELAY)
            return RetryAt(now + delay, describe(error))
        case _:
            return RetryAt(now + retry_delay(attempt, jitter), describe(error))


def describe(error: Exception) -> str:
    """The text saved with the job.

    Only the queue's own errors keep their message, which the handler wrote for this purpose.
    Any other exception keeps only its type: its message may quote data (an address, a value
    the database rejected) that must not be stored or shown.
    """
    if isinstance(error, PermanentJobError | RetryJobLater):
        text = f"{type(error).__name__}: {error}"
    else:
        text = type(error).__name__
    return text[:ERROR_MAX_LENGTH]
