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

from fastapi import Depends, Request
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.shared.domain.clock import Clock


def db_session(request: Request) -> Iterator[Session]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        yield session


def app_clock(request: Request) -> Clock:
    clock: Clock = request.app.state.clock
    return clock


DbSession = Annotated[Session, Depends(db_session)]
AppClock = Annotated[Clock, Depends(app_clock)]
