"""Queue fixtures: a probe table the test handlers write to, and helpers to enqueue and run."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from datetime import datetime
from uuid import UUID

import pytest
from pydantic import JsonValue
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.settings import DatabaseSettings
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.adapters.job_queue import (
    JobHandler,
    PostgresJobExecutor,
    PostgresJobQueue,
    enqueue_job,
)
from mi_conjunto.shared.api import ManualClock
from mi_conjunto.shared.application.run_jobs import RunJobs

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"


@pytest.fixture
def job_probe(owner_engine: Engine) -> Iterator[None]:
    """`public.job_probe`, under the approved RLS policy: what a handler writes."""
    app_user = DatabaseSettings().sqlalchemy_app_url().username
    with owner_engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE public.job_probe "
                "(job_id uuid PRIMARY KEY, community_id uuid NOT NULL, seen_context text)"
            )
        )
        connection.execute(
            text(
                "CREATE POLICY isolation ON public.job_probe "
                f"USING (community_id = {CONTEXT}) WITH CHECK (community_id = {CONTEXT})"
            )
        )
        connection.execute(text("ALTER TABLE public.job_probe ENABLE ROW LEVEL SECURITY"))
        connection.execute(text("ALTER TABLE public.job_probe FORCE ROW LEVEL SECURITY"))
        connection.execute(text(f'GRANT SELECT, INSERT ON public.job_probe TO "{app_user}"'))
    yield
    with owner_engine.begin() as connection:
        connection.execute(text("DROP TABLE public.job_probe"))


def write_probe(session: Session, job_id: UUID, community_id: UUID) -> None:
    session.execute(
        text(
            "INSERT INTO public.job_probe "
            "VALUES (:j, :c, current_setting('app.community_id', true))"
        ),
        {"j": job_id, "c": community_id},
    )


@pytest.fixture
def enqueue(session_factory: sessionmaker[Session], clock: ManualClock) -> Callable[..., UUID]:
    def enqueue_(
        community_id: UUID,
        kind: str = "probe",
        payload: Mapping[str, JsonValue] | None = None,
        run_after: datetime | None = None,
    ) -> UUID:
        with session_factory() as session:
            set_community_context(session, community_id)
            job_id = enqueue_job(
                session,
                community_id=community_id,
                kind=kind,
                payload=payload or {},
                now=clock.now(),
                run_after=run_after,
            )
            session.commit()
        return job_id

    return enqueue_


@pytest.fixture
def make_runner(
    worker_engine: Engine, session_factory: sessionmaker[Session], clock: ManualClock
) -> Callable[[Mapping[str, JobHandler]], RunJobs]:
    def make(handlers: Mapping[str, JobHandler]) -> RunJobs:
        return RunJobs(
            PostgresJobQueue(worker_engine),
            PostgresJobExecutor(session_factory, handlers),
            clock,
            elapsed=lambda: 0.0,  # no time budget: run until the queue has nothing due
            jitter=lambda: 0.0,
        )

    return make


def job_state(
    session_factory: sessionmaker[Session], job_id: UUID, community_id: UUID
) -> dict[str, object]:
    with session_factory() as session:
        set_community_context(session, community_id)
        row = session.execute(
            text(
                "SELECT status, attempts, run_after, finished_at, last_error "
                "FROM shared.job WHERE id = :id"
            ),
            {"id": job_id},
        ).one()
    return dict(row._mapping)
