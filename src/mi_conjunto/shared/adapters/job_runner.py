"""What `POST /internal/jobs/run` needs, built once at start-up (main.py) into `app.state`."""

from __future__ import annotations

import hmac
import random
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Final

from fastapi import Depends, Request
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.shared.adapters.job_queue import JobHandler, PostgresJobExecutor, PostgresJobQueue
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

    @classmethod
    def build(
        cls,
        *,
        secret: SecretStr,
        worker_engine: Engine,
        sessions: sessionmaker[Session],
        handlers: Mapping[str, JobHandler],
        clock: Clock,
    ) -> JobRunner:
        run_jobs = RunJobs(
            PostgresJobQueue(worker_engine),
            PostgresJobExecutor(sessions, handlers),
            clock,
            elapsed=time.monotonic,
            jitter=_jitter,
        )
        return cls(secret, run_jobs)

    def authorizes(self, authorization: str | None) -> bool:
        """`Authorization: Bearer <secret>`, compared in constant time."""
        expected = f"Bearer {self.secret.get_secret_value()}".encode()
        return hmac.compare_digest((authorization or "").encode(), expected)

    def run(self) -> RunReport:
        return self.run_jobs(self.budget_seconds)


def job_runner(request: Request) -> JobRunner:
    runner: JobRunner = request.app.state.jobs
    return runner


Runner = Annotated[JobRunner, Depends(job_runner)]
