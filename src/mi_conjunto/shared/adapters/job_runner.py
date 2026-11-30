"""What `POST /internal/jobs/run` needs, built once at start-up (main.py) into `app.state`."""

from __future__ import annotations

import hmac
import random
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Final

from fastapi import Depends, Request
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.shared.adapters.job_queue import (
    JobHandler,
    PostgresJobExecutor,
    PostgresJobQueue,
    ensure_pending,
)
from mi_conjunto.shared.application.run_jobs import RunJobs, RunReport
from mi_conjunto.shared.domain.clock import Clock

# One call works for about this long, then answers; the cron calls again a minute later.
BUDGET_SECONDS: Final = 20.0


def _jitter() -> float:
    return random.uniform(-1, 1)


@dataclass(frozen=True, slots=True)
class JobRunner:
    secret: SecretStr
    run_jobs: RunJobs
    budget_seconds: float = BUDGET_SECONDS
    # Recurring global jobs whose broken chain each call restarts (see `ensure_pending`).
    recurring: tuple[str, ...] = ()
    ensure_recurring: Callable[[], None] | None = None

    @classmethod
    def build(
        cls,
        *,
        secret: SecretStr,
        worker_engine: Engine,
        sessions: sessionmaker[Session],
        handlers: Mapping[str, JobHandler],
        clock: Clock,
        recurring: Sequence[str] = (),
    ) -> JobRunner:
        unhandled = sorted(set(recurring) - set(handlers))
        if unhandled:
            # It would fail at once and be queued again on every call: a failed row per minute.
            raise ValueError(f"Recurring job kinds without a handler: {', '.join(unhandled)}")
        run_jobs = RunJobs(
            PostgresJobQueue(worker_engine),
            PostgresJobExecutor(sessions, handlers),
            clock,
            elapsed=time.monotonic,
            jitter=_jitter,
        )

        def ensure_recurring() -> None:
            with sessions.begin() as session:
                for kind in recurring:
                    ensure_pending(session, kind=kind, now=clock.now())

        return cls(
            secret,
            run_jobs,
            recurring=tuple(recurring),
            ensure_recurring=ensure_recurring if recurring else None,
        )

    def authorizes(self, authorization: str | None) -> bool:
        """`Authorization: Bearer <secret>`, compared in constant time."""
        expected = f"Bearer {self.secret.get_secret_value()}".encode()
        return hmac.compare_digest((authorization or "").encode(), expected)

    def run(self) -> RunReport:
        # Jobs first, the restart after: a failing restart answers 500 (the cron sees it) but
        # never keeps the queue from running. A restarted chain runs on the next call.
        report = self.run_jobs(self.budget_seconds)
        if self.ensure_recurring is not None:
            self.ensure_recurring()
        return report


def job_runner(request: Request) -> JobRunner:
    runner: JobRunner = request.app.state.jobs
    return runner


Runner = Annotated[JobRunner, Depends(job_runner)]
