"""Internal endpoint the external cron calls every minute to run due jobs.

Not part of the public contract (`include_in_schema=False`): the web app never calls it. It
is protected by its own secret, never a user's JWT, and answers only counts.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel

from mi_conjunto.shared.adapters.job_runner import Runner
from mi_conjunto.shared.adapters.web import ErrorResponse

router = APIRouter(prefix="/internal/jobs", tags=["internal"], include_in_schema=False)


class RunJobsResponse(BaseModel):
    processed: int
    failed: int
    remaining: int


@router.post(
    "/run",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Wrong secret"}
    },
)
def run_jobs(
    runner: Runner, authorization: Annotated[str | None, Header()] = None
) -> RunJobsResponse:
    if not runner.authorizes(authorization):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    report = runner.run()
    return RunJobsResponse(
        processed=report.processed, failed=report.failed, remaining=report.remaining
    )
