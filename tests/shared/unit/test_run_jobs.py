"""RunJobs with fake ports: what one call of the cron does with each job's outcome."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from mi_conjunto.shared.adapters.clock import ManualClock
from mi_conjunto.shared.application.run_jobs import (
    LOST_ATTEMPT,
    Execution,
    RunJobs,
    RunReport,
)
from mi_conjunto.shared.domain.jobs import LEASE, ClaimedJob, PermanentJobError

START = datetime(2026, 3, 1, 15, tzinfo=UTC)


@dataclass
class FakeQueue:
    jobs: list[ClaimedJob]
    claims: list[tuple[datetime, datetime]] = field(default_factory=list)
    retried: list[tuple[ClaimedJob, datetime, str]] = field(default_factory=list)
    failed: list[tuple[ClaimedJob, str]] = field(default_factory=list)

    def claim(self, now: datetime, lease_until: datetime) -> ClaimedJob | None:
        self.claims.append((now, lease_until))
        return self.jobs.pop(0) if self.jobs else None

    def retry(self, job: ClaimedJob, when: datetime, error: str) -> None:
        self.retried.append((job, when, error))

    def fail(self, job: ClaimedJob, now: datetime, error: str) -> None:
        self.failed.append((job, error))

    def remaining(self, now: datetime) -> int:
        return len(self.jobs)


@dataclass
class FakeExecutor:
    errors: dict[int, Exception] = field(default_factory=dict)  # by attempt number
    ran: list[ClaimedJob] = field(default_factory=list)
    skipped: bool = False  # the row was finished or held by someone else meanwhile

    def execute(self, job: ClaimedJob, now: datetime) -> Execution:
        self.ran.append(job)
        if job.attempt in self.errors:
            raise self.errors[job.attempt]
        return Execution.SKIPPED if self.skipped else Execution.DONE


def job(attempt: int = 1) -> ClaimedJob:
    return ClaimedJob(uuid4(), uuid4(), attempt)


def run(queue: FakeQueue, executor: FakeExecutor, *, ticks: list[float] | None = None) -> RunReport:
    clock = ManualClock(START)
    timer = iter(ticks or [0.0] * 100)
    use_case = RunJobs(queue, executor, clock, elapsed=lambda: next(timer), jitter=lambda: 0.0)
    return use_case(20.0)


def test_runs_every_due_job_and_reports_counts() -> None:
    queue = FakeQueue([job(), job()])
    executor = FakeExecutor()
    assert run(queue, executor) == RunReport(processed=2, failed=0, remaining=0)
    assert len(executor.ran) == 2


def test_claims_hide_the_job_for_the_lease() -> None:
    queue = FakeQueue([job()])
    run(queue, FakeExecutor())
    assert queue.claims[0] == (START, START + LEASE)


def test_a_failed_attempt_is_retried_after_the_backoff() -> None:
    failing = job(attempt=1)
    queue = FakeQueue([failing])
    report = run(queue, FakeExecutor({1: ConnectionError("down")}))
    assert report == RunReport(processed=1, failed=1, remaining=0)
    assert queue.retried == [(failing, START + timedelta(minutes=1), "ConnectionError")]


def test_a_permanent_error_fails_the_job() -> None:
    queue = FakeQueue([job()])
    run(queue, FakeExecutor({1: PermanentJobError("bad address")}))
    assert [error for _, error in queue.failed] == ["PermanentJobError: bad address"]
    assert queue.retried == []


def test_a_claim_past_the_last_attempt_fails_without_running() -> None:
    # The fifth attempt died before recording anything; its lease ended and it was claimed again.
    lost = job(attempt=6)
    queue = FakeQueue([lost])
    executor = FakeExecutor()
    report = run(queue, executor)
    assert report == RunReport(processed=1, failed=1, remaining=0)
    assert queue.failed == [(lost, LOST_ATTEMPT)]
    assert executor.ran == []


def test_stops_when_the_time_budget_is_spent() -> None:
    queue = FakeQueue([job(), job(), job()])
    # deadline from 0.0 is 20.0; the second check is already past it.
    report = run(queue, FakeExecutor(), ticks=[0.0, 5.0, 21.0])
    assert report == RunReport(processed=1, failed=0, remaining=2)


def test_an_empty_queue_answers_zeros() -> None:
    assert run(FakeQueue([]), FakeExecutor()) == RunReport(0, 0, 0)


def test_a_skipped_execution_is_not_counted_as_processed() -> None:
    queue = FakeQueue([job()])
    assert run(queue, FakeExecutor(skipped=True)) == RunReport(processed=0, failed=0, remaining=0)
    assert (queue.retried, queue.failed) == ([], [])
