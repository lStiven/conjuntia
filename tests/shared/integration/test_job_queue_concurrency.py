"""(C) Two workers never take the same job and never wait on each other (`SKIP LOCKED`).

Competitors are the job worker role, each on its own connection, as two overlapping calls of
the cron would be. Checked against the mechanism: without `SKIP LOCKED` the second test fails
(the held claim makes the other worker wait, and its `lock_timeout` turns the wait into an
error); the first still passes then, because a plain `FOR UPDATE` also prevents duplicates,
only by waiting. Without any row lock both workers could take the same job.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import UUID, uuid4

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker
from tests.shared.integration.conftest import job_state

from mi_conjunto.shared.adapters.job_queue import (
    _CLAIM,
    Job,
    PostgresJobExecutor,
    PostgresJobQueue,
)
from mi_conjunto.shared.api import ManualClock
from mi_conjunto.shared.application.run_jobs import Execution, RunJobs, RunReport
from mi_conjunto.shared.domain.jobs import LEASE, ClaimedJob

A = uuid4()
B = uuid4()


def test_two_workers_claiming_at_once_never_take_the_same_job(
    worker_engine: Engine, enqueue: Callable[..., UUID], clock: ManualClock
) -> None:
    jobs = {enqueue(A if n % 2 else B) for n in range(20)}
    competitors = 2
    start = Barrier(competitors)
    queue = PostgresJobQueue(worker_engine)  # each claim opens its own connection

    def drain() -> list[UUID]:
        start.wait()
        taken: list[UUID] = []
        while job := queue.claim(clock.now(), clock.now() + LEASE):
            taken.append(job.id)
        return taken

    with ThreadPoolExecutor(max_workers=competitors) as pool:
        first, second = pool.map(lambda _: drain(), range(competitors))

    assert set(first).isdisjoint(second)
    assert sorted(first + second) == sorted(jobs)
    assert first and second  # both really competed


def test_a_worker_never_waits_for_a_job_another_worker_holds(
    worker_engine: Engine, enqueue: Callable[..., UUID], clock: ManualClock
) -> None:
    held_job, free_job = enqueue(A), enqueue(B)
    params = {"now": clock.now(), "lease_until": clock.now() + LEASE}
    with worker_engine.connect() as holder, worker_engine.connect() as other:
        holder.begin()
        held = holder.execute(_CLAIM, params).one().id  # locked until this transaction ends
        other.begin()
        other.execute(text("SET LOCAL lock_timeout = '200ms'"))  # waiting would raise
        taken = other.execute(_CLAIM, params).one().id
        assert other.execute(_CLAIM, params).first() is None
        other.rollback()
        holder.rollback()
    assert {held, taken} == {held_job, free_job}


def test_a_running_job_stays_locked_even_after_its_lease_ends(
    worker_engine: Engine,
    session_factory: sessionmaker[Session],
    enqueue: Callable[..., UUID],
    make_runner: Callable[..., RunJobs],
    clock: ManualClock,
) -> None:
    """A handler that outlives its lease never runs twice: the executor holds the row lock, so a
    second claim skips the row without waiting, and a second executor skips it too."""
    job_id = enqueue(A)
    seen: dict[str, object] = {}

    def slow_handler(_: Session, job: Job) -> None:
        clock.advance(LEASE + timedelta(minutes=1))  # the lease is over while this still runs
        with worker_engine.connect() as other:
            other.begin()
            other.execute(text("SET LOCAL lock_timeout = '200ms'"))  # waiting would raise
            seen["claim"] = other.execute(
                _CLAIM, {"now": clock.now(), "lease_until": clock.now() + LEASE}
            ).first()
            other.rollback()
        claimed_again = ClaimedJob(job.id, job.community_id, job.attempt)
        seen["execution"] = PostgresJobExecutor(session_factory, {}).execute(
            claimed_again, clock.now()
        )

    assert make_runner({"probe": slow_handler})(20.0) == RunReport(1, 0, 0)
    assert seen == {"claim": None, "execution": Execution.SKIPPED}
    state = job_state(session_factory, job_id, A)
    assert (state["status"], state["attempts"]) == ("done", 1)
