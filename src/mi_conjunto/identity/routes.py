"""FastAPI endpoints of identity. They do not hang from a community: login comes first."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Cookie, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, SecretStr

from mi_conjunto.identity.adapters.postgres import (
    PostgresAccountRepository,
    PostgresLoginAttempts,
    PostgresPlatformAdministrators,
)
from mi_conjunto.identity.adapters.refresh_tokens import PostgresRefreshTokens, RandomSecretTokens
from mi_conjunto.identity.adapters.session_cookie import (
    COOKIE_NAME,
    CSRF_RESPONSES,
    SameSiteOnly,
)
from mi_conjunto.identity.adapters.web import AUTHENTICATED_RESPONSES, CurrentAccount, Services
from mi_conjunto.identity.application.authenticate import IsPlatformAdministrator
from mi_conjunto.identity.application.login import Login, LoginRejected, LoginRejection
from mi_conjunto.identity.application.sessions import (
    EndSession,
    RefreshSession,
    Session,
    StartSession,
)
from mi_conjunto.shared.api import AppClock, DbSession, ErrorResponse

router = APIRouter(prefix="/identity", tags=["identity"])


class LoginRequest(BaseModel):
    email: EmailStr
    password: SecretStr


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class AccountResponse(BaseModel):
    id: UUID
    email: str
    full_name: str
    is_platform_administrator: bool


@router.post(
    "/token",
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "model": ErrorResponse,
            "description": "Wrong email or password",
            "headers": {"WWW-Authenticate": {"schema": {"type": "string"}}},
        },
        status.HTTP_429_TOO_MANY_REQUESTS: {
            "model": ErrorResponse,
            "description": "Too many failed attempts",
            "headers": {
                "Retry-After": {
                    "description": "Seconds to wait before trying again",
                    "schema": {"type": "integer"},
                }
            },
        },
    },
)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: DbSession,
    services: Services,
    clock: AppClock,
) -> TokenResponse:
    """Answers the access token and sets the refresh cookie (`httpOnly`, never in the body)."""
    ip = request.client.host if request.client else "unknown"
    start = StartSession(
        PostgresRefreshTokens(session), RandomSecretTokens(), services.tokens, clock
    )
    use_case = Login(
        PostgresAccountRepository(session),
        services.hasher,
        start,
        PostgresLoginAttempts(session),
        clock,
    )
    outcome = use_case(body.email, body.password.get_secret_value(), ip)
    # Committed before answering, so a failed attempt counts even when the answer is 401.
    session.commit()

    match outcome:
        case Session() as opened:
            return _answer(opened, response, services, clock)
        case LoginRejected(reason=LoginRejection.TOO_MANY_ATTEMPTS, retry_after=retry_after):
            wait = int(retry_after.total_seconds()) if retry_after else 0
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many failed attempts, try again later",
                headers={"Retry-After": str(wait)},
            )
        case LoginRejected():
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                detail="Wrong email or password",
                headers={"WWW-Authenticate": "Bearer"},
            )


@router.get("/me", responses=AUTHENTICATED_RESPONSES)
def me(account: CurrentAccount, session: DbSession, clock: AppClock) -> AccountResponse:
    is_administrator = IsPlatformAdministrator(PostgresPlatformAdministrators(session), clock)
    return AccountResponse(
        id=account.id,
        email=str(account.email),
        full_name=account.full_name,
        is_platform_administrator=is_administrator(account.id),
    )


_NO_SESSION = "No valid session"


@router.post(
    "/refresh",
    dependencies=[SameSiteOnly],
    responses={
        **CSRF_RESPONSES,
        status.HTTP_401_UNAUTHORIZED: {
            "model": ErrorResponse,
            "description": "No valid session: missing, expired or revoked refresh cookie",
        },
    },
)
def refresh(
    response: Response,
    session: DbSession,
    services: Services,
    clock: AppClock,
    refresh_token: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
) -> TokenResponse:
    """Rotates the refresh cookie and answers a new access token."""
    if not refresh_token:
        raise _session_ended(services)
    use_case = RefreshSession(
        PostgresRefreshTokens(session),
        RandomSecretTokens(),
        services.tokens,
        PostgresAccountRepository(session),
        clock,
    )
    outcome = use_case(refresh_token)
    # Committed before answering: a revoked family stays revoked even when the answer is 401.
    session.commit()
    if not isinstance(outcome, Session):
        raise _session_ended(services)
    return _answer(outcome, response, services, clock)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[SameSiteOnly],
    responses=CSRF_RESPONSES,
)
def logout(
    response: Response,
    session: DbSession,
    services: Services,
    clock: AppClock,
    refresh_token: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
) -> None:
    """Ends the whole session (every token of its family) and removes the cookie. Without a
    valid cookie it still answers 204: there is nothing left to close."""
    if refresh_token:
        EndSession(PostgresRefreshTokens(session), RandomSecretTokens(), clock)(refresh_token)
        session.commit()
    response.headers["set-cookie"] = services.cookie.clearing_header()


def _answer(
    opened: Session, response: Response, services: Services, clock: AppClock
) -> TokenResponse:
    now = clock.now()
    services.cookie.set(response, opened.refresh, opened.refresh_expires_at, now)
    seconds = int((opened.access.expires_at - now).total_seconds())
    return TokenResponse(access_token=opened.access.value, expires_in=seconds)


def _session_ended(services: Services) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        detail=_NO_SESSION,
        headers={"Set-Cookie": services.cookie.clearing_header()},
    )
