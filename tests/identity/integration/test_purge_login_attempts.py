"""The hourly clean-up of failed logins, run through the real queue as a global job."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.identity.adapters import jobs as identity_jobs
from mi_conjunto.identity.api import PURGE_LOGIN_ATTEMPTS, PurgeLoginAttemptsHandler
from mi_conjunto.shared.adapters.job_queue import (
    PostgresJobExecutor,
    PostgresJobQueue,
    enqueue_job,
)
from mi_conjunto.shared.api import ManualClock
from mi_conjunto.shared.application.run_jobs import RunJobs


def attempt(session: Session, email: str, at_offset: timedelta, clock: ManualClock) -> None:
    session.execute(
        text(
            "INSERT INTO identity.login_attempt (email, ip, attempted_at) "
            "VALUES (:e, '1.1.1.1', :at)"
        ),
        {"e": email, "at": clock.now() + at_offset},
    )


def runner(worker_engine: Engine, factory: sessionmaker[Session], clock: ManualClock) -> RunJobs:
    return RunJobs(
        PostgresJobQueue(worker_engine),
        PostgresJobExecutor(factory, {PURGE_LOGIN_ATTEMPTS: PurgeLoginAttemptsHandler(clock)}),
        clock,
        elapsed=lambda: 0.0,
        jitter=lambda: 0.0,
    )


def test_attempts_older_than_a_day_are_deleted_and_the_next_run_is_queued_an_hour_later(
    session_factory: sessionmaker[Session], worker_engine: Engine, clock: ManualClock
) -> None:
    with session_factory.begin() as session:
        attempt(session, "old@example.com", -timedelta(hours=24, seconds=1), clock)
        attempt(session, "edge@example.com", -timedelta(hours=24), clock)
        attempt(session, "recent@example.com", -timedelta(hours=1), clock)
        enqueue_job(
            session, community_id=None, kind=PURGE_LOGIN_ATTEMPTS, payload={}, now=clock.now()
        )

    report = runner(worker_engine, session_factory, clock)(budget_seconds=1)

    assert (report.processed, report.failed) == (1, 0)
    with session_factory() as session:
        left = (
            session.execute(text("SELECT email FROM identity.login_attempt ORDER BY email"))
            .scalars()
            .all()
        )
        pending = (
            session.execute(text("SELECT run_after FROM shared.job WHERE status = 'pending'"))
            .scalars()
            .all()
        )
    assert left == ["edge@example.com", "recent@example.com"]  # exactly 24 h old is kept
    assert pending == [clock.now() + timedelta(hours=1)]  # one successor, not due yet


def test_the_chain_continues_every_hour(
    session_factory: sessionmaker[Session], worker_engine: Engine, clock: ManualClock
) -> None:
    with session_factory.begin() as session:
        enqueue_job(
            session, community_id=None, kind=PURGE_LOGIN_ATTEMPTS, payload={}, now=clock.now()
        )
    run = runner(worker_engine, session_factory, clock)

    for _ in range(3):
        assert run(budget_seconds=1).processed == 1
        assert run(budget_seconds=1).processed == 0  # the successor waits for its hour
        clock.advance(timedelta(hours=1))

    with session_factory() as session:
        states = session.execute(
            text("SELECT status, count(*) FROM shared.job GROUP BY status ORDER BY status")
        ).all()
    assert [(row.status, row.count) for row in states] == [("done", 3), ("pending", 1)]


def test_a_failed_run_rolls_back_its_successor_and_the_retry_queues_exactly_one(
    session_factory: sessionmaker[Session],
    worker_engine: Engine,
    clock: ManualClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Failing:
        def __init__(self, session: Session) -> None:
            self._session = session

        def delete_before(self, instant: object) -> int:
            raise RuntimeError("the delete failed after the successor was queued")

    with session_factory.begin() as session:
        attempt(session, "old@example.com", -timedelta(hours=30), clock)
        enqueue_job(
            session, community_id=None, kind=PURGE_LOGIN_ATTEMPTS, payload={}, now=clock.now()
        )
    run = runner(worker_engine, session_factory, clock)

    with monkeypatch.context() as broken:
        broken.setattr(identity_jobs, "PostgresLoginAttempts", Failing)
        assert run(budget_seconds=1).failed == 1  # this run raised; the job is retried later

    def snapshot() -> tuple[list[str], list[tuple[str, int]]]:
        with session_factory() as session:
            left = session.execute(text("SELECT email FROM identity.login_attempt")).scalars().all()
            states = session.execute(
                text("SELECT status, count(*) FROM shared.job GROUP BY status ORDER BY status")
            ).all()
        return list(left), [(row.status, row.count) for row in states]

    # Nothing of the failed run survived: the attempt is still there and no successor exists.
    assert snapshot() == (["old@example.com"], [("pending", 1)])

    clock.advance(timedelta(hours=1))  # past any backoff
    assert run(budget_seconds=1).processed == 1
    assert snapshot() == ([], [("done", 1), ("pending", 1)])  # exactly one successor
