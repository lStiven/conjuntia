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
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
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


def install_validation_errors(app: FastAPI) -> None:
    """Every request validation error answers `UnprocessableResponse` without the input."""
    app.add_exception_handler(RequestValidationError, _answer_validation_error)


def db_session(request: Request) -> Iterator[Session]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        yield session


def app_clock(request: Request) -> Clock:
    clock: Clock = request.app.state.clock
    return clock


DbSession = Annotated[Session, Depends(db_session)]
AppClock = Annotated[Clock, Depends(app_clock)]
