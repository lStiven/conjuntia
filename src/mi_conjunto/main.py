"""Composition root: builds the FastAPI application and mounts each module's routes.

It is the only place that knows every module at once. Modules talk to each
other only through their `api.py`. What the routes need (sessions, clock,
identity's hasher and token service) is built at start-up, in the lifespan, and
kept in `app.state`: creating the app connects to nothing and reads no secret.
"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from mi_conjunto.account_status.routes import router as account_status
from mi_conjunto.assemblies.routes import router as assemblies
from mi_conjunto.communities.routes import router as communities
from mi_conjunto.database import create_app_db_engine, make_session_factory
from mi_conjunto.gatehouse.routes import router as gatehouse
from mi_conjunto.identity.adapters.web import IdentityServices
from mi_conjunto.identity.routes import router as identity
from mi_conjunto.lottery.routes import router as lottery
from mi_conjunto.notifications.routes import router as notifications
from mi_conjunto.reservations.routes import router as reservations
from mi_conjunto.residents.routes import router as residents
from mi_conjunto.service_requests.routes import router as service_requests
from mi_conjunto.settings import AuthSettings
from mi_conjunto.shared.api import SystemClock, install_validation_errors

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


class Health(BaseModel):
    status: Literal["ok"]


def health() -> Health:
    """Answers without touching any database: it only tells whether the process is alive."""
    return Health(status="ok")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    auth = AuthSettings()
    engine = create_app_db_engine()
    app.state.session_factory = make_session_factory(engine)
    app.state.clock = SystemClock()
    app.state.identity = IdentityServices.build(auth.jwt_secret.get_secret_value())
    try:
        yield
    finally:
        engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(title="Mi Conjunto", lifespan=lifespan)
    install_validation_errors(app)
    app.add_api_route("/health", health, methods=["GET"], tags=["health"])
    for router in ROUTERS:
        app.include_router(router)
    return app


app = create_app()
