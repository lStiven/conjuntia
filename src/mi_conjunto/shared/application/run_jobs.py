"""Run due jobs for a bounded time: what one call of the external cron does.

Each job is claimed by the job worker role (`JobQueue`), which sees due jobs of every
community but not their contents, and then run by the application role inside the job's
community (`JobExecutor`), so row-level security applies to everything the handler touches.
One short transaction per step; nothing is kept in memory between calls.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum, auto
from typing import Protocol

from mi_conjunto.shared.domain.clock import Clock
from mi_conjunto.shared.domain.jobs import (
    LEASE,
    MAX_ATTEMPTS,
    ClaimedJob,
    FailForGood,
    RetryAt,
    after_failure,
)

LOST_ATTEMPT = "The last attempt did not finish (the process stopped before committing)."


class JobQueue(Protocol):
    """The worker role's view of the queue: ids, communities, states and times only."""

    def claim(self, now: datetime, lease_until: datetime) -> ClaimedJob | None:
        """Take the next due job no one else holds (`SKIP LOCKED`), count the attempt and hide
        it until `lease_until`; commit before returning, so a crash cannot lose the count."""
        ...

    def retry(self, job: ClaimedJob, when: datetime, error: str) -> None: ...

    def fail(self, job: ClaimedJob, now: datetime, error: str) -> None: ...

    def remaining(self, now: datetime) -> int:
        """Jobs still pending whose time has come."""
        ...


class Execution(Enum):
    DONE = auto()
    SKIPPED = auto()  # finished or held by someone else meanwhile: nothing to do


class JobExecutor(Protocol):
    def execute(self, job: ClaimedJob, now: datetime) -> Execution:
        """Run the job's handler and mark it done in one transaction, in its community.

        If the handler raises, the transaction rolls back and the exception propagates."""
        ...


@dataclass(frozen=True, slots=True)
class RunReport:
    processed: int  # attempts finished in this call, successful or not (a skipped one is not)
    failed: int  # of those, the ones that failed (to be retried or failed for good)
    remaining: int  # due jobs still pending when the call ended


class RunJobs:
    def __init__(
        self,
        queue: JobQueue,
        executor: JobExecutor,
        clock: Clock,
        *,
        elapsed: Callable[[], float],
        jitter: Callable[[], float],
    ) -> None:
        """`elapsed` reads a monotonic timer in seconds; `jitter` draws a number in [-1, 1]."""
        self._queue = queue
        self._executor = executor
        self._clock = clock
        self._elapsed = elapsed
        self._jitter = jitter

    def __call__(self, budget_seconds: float) -> RunReport:
        deadline = self._elapsed() + budget_seconds
        processed = failed = 0
        while self._elapsed() < deadline:
            now = self._clock.now()
            job = self._queue.claim(now, now + LEASE)
            if job is None:
                break
            if job.attempt > MAX_ATTEMPTS:
                # The previous (last allowed) attempt died before it could record anything.
                self._queue.fail(job, now, LOST_ATTEMPT)
                outcome = _Outcome.FAILED
            else:
                outcome = self._run(job)
            if outcome is not _Outcome.SKIPPED:
                processed += 1
            if outcome is _Outcome.FAILED:
                failed += 1
        return RunReport(processed, failed, self._queue.remaining(self._clock.now()))

    def _run(self, job: ClaimedJob) -> _Outcome:
        try:
            execution = self._executor.execute(job, self._clock.now())
        except Exception as error:  # any handler error is recorded on the job, never lost
            now = self._clock.now()
            match after_failure(job.attempt, error, now=now, jitter=self._jitter()):
                case RetryAt(when=when, error=text):
                    self._queue.retry(job, when, text)
                case FailForGood(error=text):
                    self._queue.fail(job, now, text)
            return _Outcome.FAILED
        return _Outcome.SKIPPED if execution is Execution.SKIPPED else _Outcome.SUCCEEDED


class _Outcome(Enum):
    SUCCEEDED = auto()
    FAILED = auto()
    SKIPPED = auto()  # nothing ran: not counted
