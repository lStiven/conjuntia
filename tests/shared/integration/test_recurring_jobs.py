"""Recurring global jobs: the runner restarts a broken chain, and never starts two (C)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.adapters.job_queue import Job, enqueue_job, ensure_pending
from mi_conjunto.shared.adapters.job_runner import JobRunner
from mi_conjunto.shared.api import ManualClock

KIND = "test.recurring"
COMPETITORS = 8


def pending(session_factory: sessionmaker[Session], kind: str = KIND) -> int:
    with session_factory() as session:
        count: int = session.execute(
            text("SELECT count(*) FROM shared.job WHERE kind = :k AND status = 'pending'"),
            {"k": kind},
        ).scalar_one()
    return count


def ensure(session_factory: sessionmaker[Session], clock: ManualClock) -> bool:
    with session_factory.begin() as session:
        return ensure_pending(session, kind=KIND, now=clock.now())


def test_it_queues_one_when_none_is_pending_and_nothing_more_after(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    assert ensure(session_factory, clock) is True
    assert ensure(session_factory, clock) is False
    assert pending(session_factory) == 1


def test_a_successor_not_due_yet_keeps_the_chain_alive(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    # A live chain: the successor waits its hour (a run in progress also waits, until its lease).
    with session_factory.begin() as session:
        enqueue_job(
            session,
            community_id=None,
            kind=KIND,
            payload={},
            now=clock.now(),
            run_after=clock.now() + timedelta(hours=1),
        )

    assert ensure(session_factory, clock) is False
    assert pending(session_factory) == 1


def test_it_restarts_a_chain_whose_job_failed_for_good(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    ensure(session_factory, clock)
    with session_factory.begin() as session:
        session.execute(
            text(
                "UPDATE shared.job SET status = 'failed', finished_at = now(), "
                "last_error = 'gave up' WHERE kind = :k"
            ),
            {"k": KIND},
        )

    assert ensure(session_factory, clock) is True
    assert pending(session_factory) == 1


def test_it_is_refused_inside_a_community(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    with session_factory() as session:
        set_community_context(session, uuid4())
        with pytest.raises(ValueError, match="outside any community"):
            ensure_pending(session, kind=KIND, now=clock.now())


def test_simultaneous_calls_start_a_single_chain(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    start = Barrier(COMPETITORS)

    def competitor() -> bool:
        start.wait()
        return ensure(session_factory, clock)

    with ThreadPoolExecutor(max_workers=COMPETITORS) as pool:
        results = [f.result() for f in [pool.submit(competitor) for _ in range(COMPETITORS)]]

    assert results.count(True) == 1
    assert pending(session_factory) == 1


def test_each_call_of_the_runner_restarts_the_chain_and_runs_it(
    session_factory: sessionmaker[Session], worker_engine: Engine, clock: ManualClock
) -> None:
    ran: list[str] = []

    def handler(session: Session, job: Job) -> None:
        ran.append(job.kind)  # a broken handler: it does not queue its successor

    runner = JobRunner.build(
        secret=SecretStr("s" * 40),
        worker_engine=worker_engine,
        sessions=session_factory,
        handlers={KIND: handler},
        clock=clock,
        recurring=(KIND,),
    )

    assert runner.run().processed == 0  # jobs first; this call only restarts the chain
    assert runner.run().processed == 1
    assert runner.run().processed == 1  # restarted although the handler dropped the chain
    assert ran == [KIND, KIND]
    assert pending(session_factory) == 1  # the restart the last call left for the next one


def test_a_runner_without_recurring_jobs_queues_nothing(
    session_factory: sessionmaker[Session], worker_engine: Engine, clock: ManualClock
) -> None:
    runner = JobRunner.build(
        secret=SecretStr("s" * 40),
        worker_engine=worker_engine,
        sessions=session_factory,
        handlers={},
        clock=clock,
    )

    assert runner.run().processed == 0
    assert pending(session_factory) == 0


def test_a_recurring_kind_without_a_handler_is_refused_at_start_up(
    session_factory: sessionmaker[Session], worker_engine: Engine, clock: ManualClock
) -> None:
    with pytest.raises(ValueError, match=r"without a handler: test\.recurring"):
        JobRunner.build(
            secret=SecretStr("s" * 40),
            worker_engine=worker_engine,
            sessions=session_factory,
            handlers={},
            clock=clock,
            recurring=(KIND,),
        )
