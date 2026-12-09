"""FastAPI dependencies every module's routes share.

The composition root (main.py) puts the session factory and the clock in
`app.state` when the application starts; routes receive them through these
dependencies and never build their own.

One session per request, shared by the route and its dependencies (authentication
already reads with it). The route calls `session.commit()` before answering; if
anything raises first, closing the session rolls everything back.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated, Final

import psycopg
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
from sqlalchemy.exc import DataError, DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.shared.domain.clock import Clock


class ErrorResponse(BaseModel):
    """The body of every error a route raises itself (`HTTPException` with a text detail)."""

    detail: str


class ValidationIssue(BaseModel):
    """One problem FastAPI found while validating the request (path, query or body)."""

    loc: list[str | int]
    msg: str
    type: str


class UnprocessableResponse(BaseModel):
    """422: FastAPI's list of validation issues, or the text of a domain rule the input broke."""

    detail: list[ValidationIssue] | str


def validation_issues(error: RequestValidationError) -> list[ValidationIssue]:
    """Where and why, never what: FastAPI's default answer echoes the rejected `input` (a
    password sent without its email would come back in plain text) and `ctx`."""
    return [
        ValidationIssue(loc=list(issue["loc"]), msg=issue["msg"], type=issue["type"])
        for issue in error.errors()
    ]


async def _answer_validation_error(_: Request, error: Exception) -> Response:
    assert isinstance(error, RequestValidationError)  # registered for that class only
    issues = [issue.model_dump() for issue in validation_issues(error)]
    return JSONResponse(status_code=422, content={"detail": issues})


NUL_ISSUE: Final = ValidationIssue(
    loc=["body"], msg="Text must not contain a NUL character", type="nul_character"
)


def is_nul_refusal(error: BaseException) -> bool:
    """psycopg refuses a NUL character in a text parameter on the client, before anything is
    sent (PostgreSQL text cannot hold it), with a `DataError` that has no SQLSTATE."""
    cause = error.orig if isinstance(error, DBAPIError) else error
    return (
        isinstance(cause, psycopg.DataError)
        and cause.sqlstate is None
        and "NUL (0x00)" in str(cause)
    )


async def _answer_nul_text(_: Request, error: Exception) -> Response:
    if not is_nul_refusal(error):
        raise error  # any other data error stays a 500, as before
    return JSONResponse(status_code=422, content={"detail": [NUL_ISSUE.model_dump()]})


def install_validation_errors(app: FastAPI) -> None:
    """Every request validation error answers `UnprocessableResponse` without the input. So
    does a NUL character in any text field (2026-12-09, found by the e2e suite: it reached
    PostgreSQL and answered 500): one handler instead of a check in every request model."""
    app.add_exception_handler(RequestValidationError, _answer_validation_error)
    app.add_exception_handler(DataError, _answer_nul_text)


def db_session(request: Request) -> Iterator[Session]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        yield session


def app_clock(request: Request) -> Clock:
    clock: Clock = request.app.state.clock
    return clock


DbSession = Annotated[Session, Depends(db_session)]
AppClock = Annotated[Clock, Depends(app_clock)]
