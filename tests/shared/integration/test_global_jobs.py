"""Global jobs (approved 2026-11-30, M7): a job with no community, run outside any community.

Row-level security still holds: a session inside a community never sees a global job, and a
session outside any community sees global jobs only, never a community's.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker
from tests.shared.integration.conftest import job_state

from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.adapters.job_queue import Job, JobHandler, enqueue_job
from mi_conjunto.shared.api import ManualClock
from mi_conjunto.shared.application.run_jobs import RunJobs, RunReport

COMMUNITY = uuid4()

type MakeRunner = Callable[[Mapping[str, JobHandler]], RunJobs]


def enqueue_global(
    session_factory: sessionmaker[Session], clock: ManualClock, kind: str = "global"
) -> UUID:
    with session_factory() as session:
        job_id = enqueue_job(
            session, community_id=None, kind=kind, payload={"n": 1}, now=clock.now()
        )
        session.commit()
    return job_id


def test_a_global_job_is_enqueued_only_outside_a_community(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    with session_factory() as session:
        set_community_context(session, COMMUNITY)
        with pytest.raises(ValueError, match="inside the job's community"):
            enqueue_job(session, community_id=None, kind="global", payload={}, now=clock.now())


def test_a_community_never_sees_a_global_job_and_no_context_sees_only_global_ones(
    session_factory: sessionmaker[Session],
    clock: ManualClock,
    enqueue: Callable[..., UUID],
) -> None:
    global_job = enqueue_global(session_factory, clock)
    community_job = enqueue(COMMUNITY)

    with session_factory() as session:
        set_community_context(session, COMMUNITY)
        assert session.execute(text("SELECT id FROM shared.job")).scalars().all() == [community_job]
    with session_factory() as session:
        assert session.execute(text("SELECT id FROM shared.job")).scalars().all() == [global_job]


def test_a_community_cannot_write_a_global_job_and_no_context_cannot_write_a_community_one(
    session_factory: sessionmaker[Session],
) -> None:
    insert = text(
        "INSERT INTO shared.job (id, community_id, kind, payload, status, attempts, "
        "run_after, created_at) VALUES (:id, :community, 'x', '{}', 'pending', 0, now(), now())"
    )
    with session_factory() as session:
        set_community_context(session, COMMUNITY)
        with pytest.raises(DBAPIError, match="row-level security"):
            session.execute(insert, {"id": uuid4(), "community": None})
    with session_factory() as session, pytest.raises(DBAPIError, match="row-level security"):
        session.execute(insert, {"id": uuid4(), "community": COMMUNITY})


def test_a_global_job_runs_outside_any_community_and_is_marked_done(
    session_factory: sessionmaker[Session], clock: ManualClock, make_runner: MakeRunner
) -> None:
    seen: list[tuple[UUID | None, str | None]] = []

    def handler(session: Session, job: Job) -> None:
        context = session.execute(
            text("SELECT NULLIF(current_setting('app.community_id', true), '')")
        ).scalar_one()
        seen.append((job.community_id, context))

    job_id = enqueue_global(session_factory, clock)
    report = make_runner({"global": handler})(20.0)

    assert report == RunReport(processed=1, failed=0, remaining=0)
    assert seen == [(None, None)]
    with session_factory() as session:
        status = session.execute(
            text("SELECT status FROM shared.job WHERE id = :id"), {"id": job_id}
        ).scalar_one()
    assert status == "done"


def test_global_and_community_jobs_share_the_queue(
    session_factory: sessionmaker[Session],
    clock: ManualClock,
    enqueue: Callable[..., UUID],
    make_runner: MakeRunner,
) -> None:
    ran: list[UUID | None] = []

    def handler(session: Session, job: Job) -> None:
        ran.append(job.community_id)

    enqueue_global(session_factory, clock, kind="probe")
    community_job = enqueue(COMMUNITY)
    report = make_runner({"probe": handler})(20.0)

    assert report.processed == 2
    assert sorted(map(str, ran)) == sorted([str(COMMUNITY), "None"])
    assert job_state(session_factory, community_job, COMMUNITY)["status"] == "done"
