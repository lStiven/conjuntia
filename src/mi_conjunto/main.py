"""Composition root: builds the FastAPI application and mounts each module's routes.

It is the only place that knows every module at once. Modules talk to each
other only through their `api.py`. What the routes need (sessions, clock,
identity's hasher and token service) is built at start-up, in the lifespan, and
kept in `app.state`: creating the app connects to nothing and reads no secret.
"""

from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from mi_conjunto.account_status.routes import router as account_status
from mi_conjunto.assemblies.routes import router as assemblies
from mi_conjunto.communities.routes import router as communities
from mi_conjunto.database import (
    create_app_db_engine,
    create_worker_db_engine,
    make_session_factory,
)
from mi_conjunto.gatehouse.routes import router as gatehouse
from mi_conjunto.identity.adapters.web import IdentityServices
from mi_conjunto.identity.routes import router as identity
from mi_conjunto.lottery.routes import router as lottery
from mi_conjunto.notifications.routes import router as notifications
from mi_conjunto.reservations.routes import router as reservations
from mi_conjunto.residents.routes import router as residents
from mi_conjunto.service_requests.routes import router as service_requests
from mi_conjunto.settings import AuthSettings, JobRunnerSettings
from mi_conjunto.shared.adapters.events import EventBus
from mi_conjunto.shared.adapters.job_runner import JobRunner
from mi_conjunto.shared.api import JobHandler, SystemClock, install_validation_errors
from mi_conjunto.shared.routes import router as internal_jobs

ROUTERS: tuple[APIRouter, ...] = (
    identity,
    communities,
    residents,
    account_status,
    gatehouse,
    assemblies,
    lottery,
    reservations,
    service_requests,
    notifications,
)


# Each kind of job and the handler that runs it; modules export their handlers from api.py.
JOB_HANDLERS: Mapping[str, JobHandler] = {}


def subscribe_reactions(bus: EventBus) -> None:
    """Every module's reactions to other modules' internal events. None yet (M8 brings the
    first event, `OwnerRemoved`)."""


class Health(BaseModel):
    status: Literal["ok"]


def health() -> Health:
    """Answers without touching any database: it only tells whether the process is alive."""
    return Health(status="ok")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    auth = AuthSettings()
    jobs = JobRunnerSettings()
    if jobs.job_runner_secret.get_secret_value() == auth.jwt_secret.get_secret_value():
        # Whoever runs the cron would hold the key that signs every account's tokens.
        raise ValueError("JOB_RUNNER_SECRET must differ from JWT_SECRET.")
    engine = create_app_db_engine()
    worker_engine = create_worker_db_engine()
    sessions = make_session_factory(engine)
    clock = SystemClock()
    events = EventBus()
    subscribe_reactions(events)
    app.state.session_factory = sessions
    app.state.clock = clock
    app.state.events = events
    app.state.identity = IdentityServices.build(auth.jwt_secret.get_secret_value())
    app.state.jobs = JobRunner.build(
        secret=jobs.job_runner_secret,
        worker_engine=worker_engine,
        sessions=sessions,
        handlers=JOB_HANDLERS,
        clock=clock,
    )
    try:
        yield
    finally:
        worker_engine.dispose()
        engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(title="Mi Conjunto", lifespan=lifespan)
    install_validation_errors(app)
    app.add_api_route("/health", health, methods=["GET"], tags=["health"])
    for router in ROUTERS:
        app.include_router(router)
    # Outside ROUTERS and the public contract: only the external cron calls it.
    app.include_router(internal_jobs)
    return app


app = create_app()
