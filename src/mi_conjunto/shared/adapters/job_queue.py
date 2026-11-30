"""The job queue on PostgreSQL: enqueue, claim and run.

Three roles meet here:

- `enqueue_job` runs in the caller's session (the application role, inside a community), so
  the job is saved in the same transaction as the fact that caused it, or not at all.
- `PostgresJobQueue` runs as the job worker role. It has `BYPASSRLS`, because it must find
  due jobs of every community before it knows which one, but its only privileges are a few
  columns of `shared.job`: it never sees `kind` or `payload`, nor any other table. Its SQL
  names those columns explicitly; a `SELECT *` would be refused.
- `PostgresJobExecutor` runs the job as the application role inside the job's community, one
  session per job, so row-level security applies to everything the handler touches.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import Engine, func, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.shared.adapters.community_context import INFO_KEY, set_community_context
from mi_conjunto.shared.adapters.tables import JobRow, JobStatus
from mi_conjunto.shared.application.run_jobs import Execution
from mi_conjunto.shared.domain.jobs import ClaimedJob, PermanentJobError


@dataclass(frozen=True, slots=True)
class Job:
    """What a handler receives. `id` is the idempotency key of any external effect: an
    attempt that succeeded at a provider but died before committing runs again."""

    id: UUID
    community_id: UUID | None  # None: a global job, run outside any community
    kind: str
    payload: Mapping[str, object]
    attempt: int


class JobHandler(Protocol):
    """Does the work of one kind of job in `session`, already inside the job's community.

    It never commits: the executor commits the handler's writes together with the job's
    `done` state. It raises `PermanentJobError` when retrying cannot help, `RetryJobLater`
    when a provider asks to wait, and any other exception for a transient failure. Every
    external call it makes has its own timeout.
    """

    def __call__(self, session: Session, job: Job) -> None: ...


def enqueue_job(
    session: Session,
    *,
    community_id: UUID | None,
    kind: str,
    payload: Mapping[str, JsonValue],
    now: datetime,
    run_after: datetime | None = None,
) -> UUID:
    """Save a job in the caller's transaction; it runs once `run_after` (default: now) passes.

    The session must already be inside `community_id` (route dependency or worker): row-level
    security would reject the row anyway, but this says why. `community_id=None` saves a global
    job (approved 2026-11-30), which needs a session outside any community and runs outside one.
    """
    if session.info.get(INFO_KEY) != community_id:
        raise ValueError("Enqueue a job from a session inside the job's community.")
    job_id = uuid4()
    session.add(
        JobRow(
            id=job_id,
            community_id=community_id,
            kind=kind,
            payload=dict(payload),
            status=JobStatus.PENDING,
            attempts=0,
            run_after=run_after or now,
            created_at=now,
        )
    )
    session.flush()
    return job_id


def ensure_pending(session: Session, *, kind: str, now: datetime) -> bool:
    """Queue a global job of `kind`, due now, unless one is already pending; `True` if queued.

    It keeps a recurring global job (one whose handler queues its successor) alive: if the chain
    broke (a run failed for good, or code without that handler ran meanwhile), the next call of
    the runner restarts it. Calls take turns on a transaction-level advisory lock per kind, so
    simultaneous calls never start two chains. A run in progress keeps its job pending until it
    commits together with its successor, so there is always one pending job while a chain lives.
    """
    if session.info.get(INFO_KEY) is not None:
        raise ValueError("A global job is ensured from a session outside any community.")
    session.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(f"shared.recurring:{kind}", 0)))
    )
    pending = session.execute(
        select(JobRow.id)
        .where(
            JobRow.kind == kind,
            JobRow.status == JobStatus.PENDING,
            JobRow.community_id.is_(None),
        )
        .limit(1)
    ).first()
    if pending is not None:
        return False
    enqueue_job(session, community_id=None, kind=kind, payload={}, now=now)
    return True


_CLAIM = text(
    """
    UPDATE shared.job SET attempts = attempts + 1, run_after = :lease_until
    WHERE id = (
        SELECT id FROM shared.job
        WHERE status = 'pending' AND run_after <= :now
        ORDER BY run_after, id
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    RETURNING id, community_id, attempts
    """
)
_RETRY = text(
    "UPDATE shared.job SET run_after = :when, last_error = :error "
    "WHERE id = :id AND status = 'pending' AND attempts = :attempt"
)
_FAIL = text(
    "UPDATE shared.job SET status = 'failed', finished_at = :now, last_error = :error "
    "WHERE id = :id AND status = 'pending' AND attempts = :attempt"
)
_REMAINING = text("SELECT count(*) FROM shared.job WHERE status = 'pending' AND run_after <= :now")


class PostgresJobQueue:
    """The job worker role's side of the queue. Each method is its own short transaction."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def claim(self, now: datetime, lease_until: datetime) -> ClaimedJob | None:
        with self._engine.begin() as connection:
            row = connection.execute(_CLAIM, {"now": now, "lease_until": lease_until}).first()
        if row is None:
            return None
        return ClaimedJob(id=row.id, community_id=row.community_id, attempt=row.attempts)

    def retry(self, job: ClaimedJob, when: datetime, error: str) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                _RETRY, {"id": job.id, "attempt": job.attempt, "when": when, "error": error}
            )

    def fail(self, job: ClaimedJob, now: datetime, error: str) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                _FAIL, {"id": job.id, "attempt": job.attempt, "now": now, "error": error}
            )

    def remaining(self, now: datetime) -> int:
        with self._engine.connect() as connection:
            count: int = connection.execute(_REMAINING, {"now": now}).scalar_one()
        return count


class PostgresJobExecutor:
    """The application role's side: runs one job in its community and marks it done."""

    def __init__(self, sessions: sessionmaker[Session], handlers: Mapping[str, JobHandler]) -> None:
        self._sessions = sessions
        self._handlers = dict(handlers)

    def execute(self, job: ClaimedJob, now: datetime) -> Execution:
        with self._sessions() as session, session.begin():
            if job.community_id is not None:
                set_community_context(session, job.community_id)
            row = session.execute(
                select(JobRow.kind, JobRow.payload, JobRow.status, JobRow.attempts)
                .where(
                    JobRow.id == job.id, JobRow.community_id.is_not_distinct_from(job.community_id)
                )
                .with_for_update(skip_locked=True)
            ).one_or_none()
            if row is None or row.status != JobStatus.PENDING or row.attempts != job.attempt:
                return Execution.SKIPPED
            handler = self._handlers.get(row.kind)
            if handler is None:
                raise PermanentJobError(f"No handler for job kind {row.kind!r}.")
            handler(
                session,
                Job(job.id, job.community_id, row.kind, row.payload, job.attempt),
            )
            session.execute(
                update(JobRow)
                .where(
                    JobRow.id == job.id, JobRow.community_id.is_not_distinct_from(job.community_id)
                )
                .values(status=JobStatus.DONE, finished_at=now, last_error=None)
            )
        return Execution.DONE
