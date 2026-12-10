"""The job that writes an assembly's minutes (M11.6), run by the shared queue.

It runs as the application role inside the assembly's community, so row-level security applies
to everything it reads. It never commits: the executor commits the minutes together with the
job's `done`.
"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.orm import Session

from mi_conjunto.assemblies.adapters.minutes_pdf import render_minutes
from mi_conjunto.assemblies.adapters.postgres_repositories import (
    PostgresAssemblyRepository,
    PostgresAttendanceRepository,
    PostgresMinutesRepository,
    PostgresMinutesSources,
    PostgresQuestionRepository,
    PostgresVoteRepository,
    SharedMinutesQueue,
)
from mi_conjunto.assemblies.application.minutes import Minutes
from mi_conjunto.assemblies.application.ports import AssemblyNotFound
from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.assemblies.domain.minutes import AssemblyNotClosed
from mi_conjunto.communities.api import CommunityId
from mi_conjunto.shared.api import Clock, Job, PermanentJobError

MALFORMED = "The job's payload is not an assembly."
GONE = "The assembly does not exist or has not closed, so it has no minutes."


class _Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    assembly_id: UUID


def build_minutes(session: Session, clock: Clock) -> Minutes:
    return Minutes(
        PostgresAssemblyRepository(session),
        PostgresAttendanceRepository(session),
        PostgresQuestionRepository(session),
        PostgresVoteRepository(session),
        PostgresMinutesSources(session),
        PostgresMinutesRepository(session),
        SharedMinutesQueue(session),
        render_minutes,
        clock,
    )


class GenerateMinutesHandler:
    """The `JobHandler` of `GENERATE_MINUTES`."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def __call__(self, session: Session, job: Job) -> None:
        if job.community_id is None:
            raise PermanentJobError(MALFORMED)
        try:
            payload = _Payload.model_validate(job.payload)
        except ValidationError as error:
            raise PermanentJobError(MALFORMED) from error
        try:
            build_minutes(session, self._clock).generate(
                CommunityId(job.community_id), AssemblyId(payload.assembly_id)
            )
        except (AssemblyNotFound, AssemblyNotClosed) as error:
            raise PermanentJobError(GONE) from error
