"""Composition root: builds the FastAPI application and mounts each module's routes.

It is the only place that knows every module at once. Modules talk to each
other only through their `api.py`. What the routes need (sessions, clock,
identity's hasher and token service) is built at start-up, in the lifespan, and
kept in `app.state`: creating the app connects to nothing and reads no secret.
"""

import re
import time
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.account_status.routes import router as account_status
from mi_conjunto.assemblies.adapters.jobs import GenerateMinutesHandler
from mi_conjunto.assemblies.adapters.reactions import VoidProxies
from mi_conjunto.assemblies.application.jobkinds import GENERATE_MINUTES
from mi_conjunto.assemblies.routes import router as assemblies
from mi_conjunto.assemblies.routes_convener import router as assemblies_convener
from mi_conjunto.assemblies.routes_minutes import router as assemblies_minutes
from mi_conjunto.assemblies.routes_proxies import router as assemblies_proxies
from mi_conjunto.assemblies.routes_proxy_code import router as assemblies_proxy_code
from mi_conjunto.assemblies.routes_questions import router as assemblies_questions
from mi_conjunto.communities.routes import platform_router as communities_platform
from mi_conjunto.communities.routes import router as communities
from mi_conjunto.database import (
    create_app_db_engine,
    create_dynamodb_client,
    create_worker_db_engine,
    make_session_factory,
)
from mi_conjunto.gatehouse.api import (
    REQUEUE_STALE_EVENTS,
    SHIP_GATE_EVENT,
    DynamoDbGateLog,
    GatehouseKeys,
    RequeueStaleEventsHandler,
    VoidWhatTheyIssued,
    gate_event_handler,
)
from mi_conjunto.gatehouse.routes import router as gatehouse
from mi_conjunto.identity.adapters.session_cookie import RefreshCookie
from mi_conjunto.identity.adapters.web import IdentityServices
from mi_conjunto.identity.api import (
    INVITATION_EMAIL,
    PURGE_LOGIN_ATTEMPTS,
    PURGE_REFRESH_TOKENS,
    InvitationActivated,
    InvitationDirectory,
    PurgeLoginAttemptsHandler,
    PurgeRefreshTokensHandler,
)
from mi_conjunto.identity.routes import router as identity
from mi_conjunto.lottery.routes import router as lottery
from mi_conjunto.notifications.adapters.dynamodb_delivery_log import DynamoDbDeliveryLog
from mi_conjunto.notifications.adapters.postgres_send_slots import PostgresSendSlots
from mi_conjunto.notifications.adapters.simulated_email import SimulatedEmailProvider
from mi_conjunto.notifications.api import (
    SEND_EMAIL,
    NoticeOfLeaseEnding,
    NoticeOfNotRenewing,
    SendEmailHandler,
    SendInvitationHandler,
)
from mi_conjunto.notifications.domain.send_rate import SendRate
from mi_conjunto.notifications.routes import router as notifications
from mi_conjunto.reservations.routes import router as reservations
from mi_conjunto.residents.adapters.reactions import link_waiting_persons
from mi_conjunto.residents.api import (
    ANNOUNCE_EXPIRY,
    AnnounceExpiryHandler,
    LeaseEnding,
    LeaseNotRenewing,
    OwnerRemoved,
    TenancyEnded,
    guard_for,
)
from mi_conjunto.residents.routes import router as residents
from mi_conjunto.residents.routes_me import router as residents_me
from mi_conjunto.residents.routes_people import router as residents_people
from mi_conjunto.service_requests.routes import router as service_requests
from mi_conjunto.settings import (
    AuthSettings,
    GatehouseSettings,
    InvitationSettings,
    JobRunnerSettings,
    NotificationSettings,
    RequestLimitSettings,
    SessionSettings,
)
from mi_conjunto.shared.adapters.events import EventBus
from mi_conjunto.shared.adapters.job_runner import JobRunner
from mi_conjunto.shared.adapters.request_limits import RequestLimits
from mi_conjunto.shared.api import (
    Clock,
    JobHandler,
    SystemClock,
    install_validation_errors,
    wire_guards,
)
from mi_conjunto.shared.routes import router as internal_jobs

ROUTERS: tuple[APIRouter, ...] = (
    identity,
    communities_platform,
    communities,
    residents,
    residents_people,
    residents_me,
    account_status,
    gatehouse,
    assemblies,
    assemblies_convener,
    assemblies_minutes,
    assemblies_proxies,
    assemblies_proxy_code,
    assemblies_questions,
    lottery,
    reservations,
    service_requests,
    notifications,
)


def _pause(delay: timedelta) -> None:
    time.sleep(delay.total_seconds())


def job_handlers(
    sessions: sessionmaker[Session],
    clock: Clock,
    settings: NotificationSettings,
    identity_services: IdentityServices,
    events: EventBus,
) -> Mapping[str, JobHandler]:
    """Each kind of job and the handler that runs it; modules export their handlers from api.py.

    Email goes to the simulated provider until a real one is chosen (approved 2026-11-22)."""
    email = SimulatedEmailProvider(per_second=settings.email_per_second, now=clock.now)
    rate = SendRate(settings.email_per_second)
    slots = PostgresSendSlots(sessions)
    dynamodb = create_dynamodb_client(settings)
    log = DynamoDbDeliveryLog(dynamodb, settings.delivery_log_table)
    return {
        SEND_EMAIL: SendEmailHandler(
            provider=email, rate=rate, slots=slots, log=log, clock=clock, pause=_pause
        ),
        # Identity decides when an invitation exists; notifications writes and sends its email.
        INVITATION_EMAIL: SendInvitationHandler(
            directory=InvitationDirectory(
                identity_services.invitation_tokens, identity_services.web_base_url
            ),
            provider=email,
            rate=rate,
            slots=slots,
            log=log,
            clock=clock,
            pause=_pause,
        ),
        PURGE_LOGIN_ATTEMPTS: PurgeLoginAttemptsHandler(clock),
        PURGE_REFRESH_TOKENS: PurgeRefreshTokensHandler(clock),
        ANNOUNCE_EXPIRY: AnnounceExpiryHandler(events.publisher, clock),
        SHIP_GATE_EVENT: gate_event_handler(
            DynamoDbGateLog(dynamodb, settings.gate_log_table), clock
        ),
        REQUEUE_STALE_EVENTS: RequeueStaleEventsHandler(clock),
        GENERATE_MINUTES: GenerateMinutesHandler(clock),
    }


def subscribe_reactions(bus: EventBus, clock: Clock) -> None:
    """Every module's reactions to other modules' internal events."""
    bus.subscribe(InvitationActivated, link_waiting_persons)
    bus.subscribe(LeaseEnding, NoticeOfLeaseEnding(clock))
    bus.subscribe(LeaseNotRenewing, NoticeOfNotRenewing(clock))
    voids = VoidWhatTheyIssued(clock)
    bus.subscribe(OwnerRemoved, voids.on_owner_removed)
    bus.subscribe(OwnerRemoved, VoidProxies(clock).on_owner_removed)
    bus.subscribe(TenancyEnded, voids.on_tenancy_ended)


class Health(BaseModel):
    status: Literal["ok"]


def health() -> Health:
    """Answers without touching any database: it only tells whether the process is alive."""
    return Health(status="ok")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    auth = AuthSettings()
    jobs = JobRunnerSettings()
    notification_settings = NotificationSettings()
    invitations = InvitationSettings()
    if jobs.job_runner_secret.get_secret_value() == auth.jwt_secret.get_secret_value():
        # Whoever runs the cron would hold the key that signs every account's tokens.
        raise ValueError("JOB_RUNNER_SECRET must differ from JWT_SECRET.")
    invitation_key = invitations.invitation_secret.get_secret_value()
    if invitation_key in {
        auth.jwt_secret.get_secret_value(),
        jobs.job_runner_secret.get_secret_value(),
    }:
        # One key must not unlock another's purpose: a leaked invitation key would sign tokens.
        raise ValueError("INVITATION_SECRET must differ from JWT_SECRET and JOB_RUNNER_SECRET.")
    gatehouse_key = GatehouseSettings().gatehouse_secret.get_secret_value()
    if gatehouse_key in {
        auth.jwt_secret.get_secret_value(),
        jobs.job_runner_secret.get_secret_value(),
        invitation_key,
    }:
        raise ValueError(
            "GATEHOUSE_SECRET must differ from JWT_SECRET, JOB_RUNNER_SECRET and INVITATION_SECRET."
        )
    engine = create_app_db_engine()
    worker_engine = create_worker_db_engine()
    sessions = make_session_factory(engine)
    clock = SystemClock()
    events = EventBus()
    subscribe_reactions(events, clock)
    app.state.session_factory = sessions
    app.state.clock = clock
    app.state.events = events
    session_settings = SessionSettings()  # pyright: ignore[reportCallIssue]
    cookie = RefreshCookie(
        path=session_settings.refresh_cookie_path,
        allowed_origin=session_settings.web_base_url,
    )
    identity_services = IdentityServices.build(
        jwt_secret=auth.jwt_secret.get_secret_value(),
        cookie=cookie,
        invitation_secret=invitation_key,
        web_base_url=session_settings.web_base_url,
    )
    app.state.identity = identity_services
    app.state.gatehouse_keys = GatehouseKeys.derive(gatehouse_key)
    app.state.gate_log = DynamoDbGateLog(
        create_dynamodb_client(notification_settings), notification_settings.gate_log_table
    )
    app.state.jobs = JobRunner.build(
        secret=jobs.job_runner_secret,
        worker_engine=worker_engine,
        sessions=sessions,
        handlers=job_handlers(sessions, clock, notification_settings, identity_services, events),
        clock=clock,
        # Recurring global jobs: each run queues the next; the runner restarts a broken chain.
        recurring=(
            PURGE_LOGIN_ATTEMPTS,
            PURGE_REFRESH_TOKENS,
            ANNOUNCE_EXPIRY,
            REQUEUE_STALE_EVENTS,
        ),
    )
    try:
        yield
    finally:
        worker_engine.dispose()
        engine.dispose()


UNITS_CSV_PATH = re.compile(r"^/communities/[^/]+/units/?$")
# The outstanding-items CSV files: `POST .../account-status/items` and `.../items/close`.
ITEMS_CSV_PATH = re.compile(r"^/communities/[^/]+/account-status/items(/close)?/?$")


def body_limit(settings: RequestLimitSettings) -> Callable[[str, str], int]:
    """The units CSV (`POST` and `PATCH .../units`) and the outstanding-items CSV files have their
    own, larger limit; any other body is JSON."""

    def limit_for(method: str, path: str) -> int:
        csv = (method in {"POST", "PATCH"} and UNITS_CSV_PATH.match(path) is not None) or (
            method == "POST" and ITEMS_CSV_PATH.match(path) is not None
        )
        return settings.units_csv_max_bytes if csv else settings.json_body_max_bytes

    return limit_for


def create_app() -> FastAPI:
    app = FastAPI(title="Mi Conjunto", lifespan=lifespan)
    limits = RequestLimitSettings()
    app.state.units_csv_max_rows = limits.units_csv_max_rows
    app.add_middleware(
        RequestLimits,
        limit_for=body_limit(limits),
        read_timeout=limits.body_read_timeout_seconds,
    )
    install_validation_errors(app)
    app.add_api_route("/health", health, methods=["GET"], tags=["health"])
    for router in ROUTERS:
        app.include_router(router)
    # Outside ROUTERS and the public contract: only the external cron calls it.
    app.include_router(internal_jobs)
    # `communities` sits below `residents`: its routes name a permission, `residents` checks it.
    wire_guards(app, guard_for)
    return app


app = create_app()
