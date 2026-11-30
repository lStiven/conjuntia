"""The job queue against PostgreSQL: the worker role claims, the application role runs.

Approved 2026-11-22: the job worker role has BYPASSRLS and only a few columns of shared.job;
each job runs as the application role inside its community, one session per job.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker
from tests.shared.integration.conftest import job_state, write_probe

from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.adapters.job_queue import Job, PostgresJobQueue, enqueue_job
from mi_conjunto.shared.api import ManualClock, PermanentJobError, RetryJobLater
from mi_conjunto.shared.application.run_jobs import LOST_ATTEMPT, RunJobs, RunReport
from mi_conjunto.shared.domain.jobs import LEASE, MAX_ATTEMPTS

A = uuid4()
B = uuid4()

type Enqueue = Callable[..., UUID]
type MakeRunner = Callable[..., RunJobs]


def probe_rows(
    session_factory: sessionmaker[Session], community_id: UUID
) -> list[tuple[UUID, str]]:
    with session_factory() as session:
        set_community_context(session, community_id)
        rows = session.execute(text("SELECT job_id, seen_context FROM public.job_probe")).all()
    return [(row.job_id, row.seen_context) for row in rows]


def writes_probe(session: Session, job: Job) -> None:
    write_probe(session, job.id, job.community_id or A)


# --- Enqueueing: same transaction as the fact, inside the community ---


def test_a_rolled_back_fact_leaves_no_job(
    session_factory: sessionmaker[Session], clock: ManualClock, worker_engine: Engine
) -> None:
    with session_factory() as session:
        set_community_context(session, A)
        enqueue_job(session, community_id=A, kind="probe", payload={}, now=clock.now())
        session.rollback()
    assert PostgresJobQueue(worker_engine).remaining(clock.now()) == 0


def test_a_job_is_enqueued_only_from_inside_its_community(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    with session_factory() as session:
        with pytest.raises(ValueError, match="inside the job's community"):
            enqueue_job(session, community_id=A, kind="probe", payload={}, now=clock.now())
        set_community_context(session, B)
        with pytest.raises(ValueError, match="inside the job's community"):
            enqueue_job(session, community_id=A, kind="probe", payload={}, now=clock.now())


def test_the_application_role_sees_and_writes_jobs_of_its_community_only(
    session_factory: sessionmaker[Session], enqueue: Enqueue
) -> None:
    job_a = enqueue(A)
    enqueue(B)
    with session_factory() as session:
        set_community_context(session, A)
        assert session.execute(text("SELECT id FROM shared.job")).scalars().all() == [job_a]
        with pytest.raises(DBAPIError, match="row-level security"):
            session.execute(
                text(
                    "INSERT INTO shared.job (id, community_id, kind, payload, status, attempts, "
                    "run_after, created_at) VALUES "
                    "(:id, :b, 'probe', '{}', 'pending', 0, now(), now())"
                ),
                {"id": uuid4(), "b": B},
            )
    with session_factory() as session:
        assert session.execute(text("SELECT count(*) FROM shared.job")).scalar_one() == 0


# --- What the job worker role can and cannot do ---


def test_the_worker_claims_due_jobs_of_every_community(
    worker_engine: Engine, enqueue: Enqueue, clock: ManualClock
) -> None:
    jobs = {enqueue(A): A, enqueue(B): B}
    queue = PostgresJobQueue(worker_engine)
    claimed = [queue.claim(clock.now(), clock.now() + LEASE) for _ in range(3)]
    assert claimed[2] is None
    assert {(job.id, job.community_id, job.attempt) for job in claimed if job} == {
        (job_id, community, 1) for job_id, community in jobs.items()
    }


@pytest.mark.parametrize(
    "query",
    [
        "SELECT kind FROM shared.job",
        "SELECT payload FROM shared.job",
        "SELECT * FROM shared.job",
        "SELECT count(*) FROM communities.unit",
        "SELECT count(*) FROM communities.community",
        "SELECT count(*) FROM identity.account",
        "UPDATE shared.job SET payload = '{}'",
        "DELETE FROM shared.job",
        "INSERT INTO shared.job (id) VALUES (gen_random_uuid())",
    ],
)
def test_the_worker_role_reads_nothing_but_the_queues_bookkeeping(
    worker_engine: Engine, query: str
) -> None:
    with worker_engine.connect() as connection, pytest.raises(ProgrammingError, match="denied"):
        connection.execute(text(query))


def test_a_job_due_later_is_not_claimed(
    worker_engine: Engine, enqueue: Enqueue, clock: ManualClock
) -> None:
    enqueue(A, run_after=clock.now() + timedelta(seconds=1))
    assert PostgresJobQueue(worker_engine).claim(clock.now(), clock.now() + LEASE) is None


# --- Running: one transaction per job, inside its community ---


@pytest.mark.usefixtures("job_probe")
def test_a_job_runs_in_its_community_and_is_done_with_its_writes(
    session_factory: sessionmaker[Session],
    enqueue: Enqueue,
    make_runner: MakeRunner,
    clock: ManualClock,
) -> None:
    job_a, job_b = enqueue(A), enqueue(B)
    report = make_runner({"probe": writes_probe})(20.0)
    assert report == RunReport(processed=2, failed=0, remaining=0)
    assert probe_rows(session_factory, A) == [(job_a, str(A))]
    assert probe_rows(session_factory, B) == [(job_b, str(B))]
    state = job_state(session_factory, job_a, A)
    assert (state["status"], state["attempts"], state["finished_at"]) == ("done", 1, clock.now())


@pytest.mark.usefixtures("job_probe")
def test_a_failed_attempt_undoes_its_writes_and_is_retried_after_the_backoff(
    session_factory: sessionmaker[Session],
    enqueue: Enqueue,
    make_runner: MakeRunner,
    clock: ManualClock,
) -> None:
    job_id = enqueue(A, payload={"to": "ana@example.com"})

    def fails_after_writing(session: Session, job: Job) -> None:
        assert job.payload == {"to": "ana@example.com"}
        writes_probe(session, job)
        raise ConnectionError("provider down, ana@example.com")

    report = make_runner({"probe": fails_after_writing})(20.0)
    assert report == RunReport(processed=1, failed=1, remaining=0)
    assert probe_rows(session_factory, A) == []
    state = job_state(session_factory, job_id, A)
    assert state == {
        "status": "pending",
        "attempts": 1,
        "run_after": clock.now() + timedelta(minutes=1),
        "finished_at": None,
        "last_error": "ConnectionError",  # never the message, which quoted an address
    }

    clock.advance(timedelta(minutes=1))
    assert make_runner({"probe": writes_probe})(20.0) == RunReport(1, 0, 0)
    state = job_state(session_factory, job_id, A)
    assert (state["status"], state["attempts"], state["last_error"]) == ("done", 2, None)


def test_five_failed_attempts_fail_the_job_for_good(
    session_factory: sessionmaker[Session],
    enqueue: Enqueue,
    make_runner: MakeRunner,
    clock: ManualClock,
) -> None:
    job_id = enqueue(A)

    def always_fails(_: Session, __: Job) -> None:
        raise TimeoutError

    runner = make_runner({"probe": always_fails})
    waits = []
    for _ in range(MAX_ATTEMPTS):
        assert runner(20.0) == RunReport(1, 1, 0)
        state = job_state(session_factory, job_id, A)
        if state["status"] == "pending":
            run_after = state["run_after"]
            assert isinstance(run_after, type(clock.now()))
            waits.append(run_after - clock.now())
            clock.advance(run_after - clock.now())
    assert waits == [timedelta(minutes=m) for m in (1, 2, 4, 8)]
    state = job_state(session_factory, job_id, A)
    assert (state["status"], state["attempts"], state["last_error"]) == (
        "failed",
        MAX_ATTEMPTS,
        "TimeoutError",
    )
    clock.advance(timedelta(days=1))
    assert runner(20.0) == RunReport(0, 0, 0)  # failed jobs are never retried


def test_a_permanent_error_fails_at_once(
    session_factory: sessionmaker[Session], enqueue: Enqueue, make_runner: MakeRunner
) -> None:
    job_id = enqueue(A)

    def invalid(_: Session, __: Job) -> None:
        raise PermanentJobError("invalid address")

    assert make_runner({"probe": invalid})(20.0) == RunReport(1, 1, 0)
    state = job_state(session_factory, job_id, A)
    assert (state["status"], state["attempts"], state["last_error"]) == (
        "failed",
        1,
        "PermanentJobError: invalid address",
    )


def test_the_providers_retry_after_is_respected(
    session_factory: sessionmaker[Session],
    enqueue: Enqueue,
    make_runner: MakeRunner,
    clock: ManualClock,
) -> None:
    job_id = enqueue(A)

    def throttled(_: Session, __: Job) -> None:
        raise RetryJobLater(timedelta(seconds=90))

    make_runner({"probe": throttled})(20.0)
    assert job_state(session_factory, job_id, A)["run_after"] == clock.now() + timedelta(seconds=90)


def test_a_job_of_unknown_kind_fails_for_good(
    session_factory: sessionmaker[Session], enqueue: Enqueue, make_runner: MakeRunner
) -> None:
    job_id = enqueue(A, kind="nobody.handles.this")
    assert make_runner({})(20.0) == RunReport(1, 1, 0)
    state = job_state(session_factory, job_id, A)
    assert state["status"] == "failed"
    assert (
        state["last_error"] == "PermanentJobError: No handler for job kind 'nobody.handles.this'."
    )


@pytest.mark.usefixtures("job_probe")
def test_an_attempt_that_died_reappears_when_its_lease_ends(
    session_factory: sessionmaker[Session],
    worker_engine: Engine,
    enqueue: Enqueue,
    make_runner: MakeRunner,
    clock: ManualClock,
) -> None:
    job_id = enqueue(A)
    # A call claimed it and then the process died: nothing ran, nothing was recorded.
    assert PostgresJobQueue(worker_engine).claim(clock.now(), clock.now() + LEASE)
    runner = make_runner({"probe": writes_probe})
    assert runner(20.0) == RunReport(0, 0, 0)
    clock.advance(LEASE)
    assert runner(20.0) == RunReport(1, 0, 0)
    state = job_state(session_factory, job_id, A)
    assert (state["status"], state["attempts"]) == ("done", 2)


def test_a_job_whose_last_attempt_died_is_failed_without_running_again(
    session_factory: sessionmaker[Session],
    worker_engine: Engine,
    enqueue: Enqueue,
    make_runner: MakeRunner,
    clock: ManualClock,
) -> None:
    job_id = enqueue(A)
    queue = PostgresJobQueue(worker_engine)
    for _ in range(MAX_ATTEMPTS):
        assert queue.claim(clock.now(), clock.now() + LEASE)
        clock.advance(LEASE)

    def must_not_run(_: Session, __: Job) -> None:
        raise AssertionError("ran a sixth time")

    assert make_runner({"probe": must_not_run})(20.0) == RunReport(1, 1, 0)
    state = job_state(session_factory, job_id, A)
    assert (state["status"], state["last_error"]) == ("failed", LOST_ATTEMPT)


def test_a_stale_retry_or_failure_does_not_touch_a_newer_attempt(
    session_factory: sessionmaker[Session],
    worker_engine: Engine,
    enqueue: Enqueue,
    clock: ManualClock,
) -> None:
    job_id = enqueue(A)
    queue = PostgresJobQueue(worker_engine)
    first = queue.claim(clock.now(), clock.now() + LEASE)
    clock.advance(LEASE)
    second = queue.claim(clock.now(), clock.now() + LEASE)
    assert first and second and second.attempt == first.attempt + 1
    before = job_state(session_factory, job_id, A)

    queue.retry(first, clock.now() + timedelta(days=1), "stale")
    queue.fail(first, clock.now(), "stale")

    assert job_state(session_factory, job_id, A) == before
