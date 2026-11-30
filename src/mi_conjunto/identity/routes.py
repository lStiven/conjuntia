"""FastAPI endpoints of identity. They do not hang from a community: login comes first."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Cookie, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field, SecretStr

from mi_conjunto.identity.adapters.jobs import SharedInvitationEmailQueue
from mi_conjunto.identity.adapters.postgres import (
    PostgresAccountRepository,
    PostgresInvitations,
    PostgresLoginAttempts,
    PostgresPlatformAdministrators,
    PostgresRefreshTokens,
)
from mi_conjunto.identity.adapters.web import (
    AUTHENTICATED_RESPONSES,
    PLATFORM_ADMINISTRATOR_RESPONSES,
    CurrentAccount,
    PlatformAdministratorId,
    Services,
)
from mi_conjunto.identity.application.activate import ActivateCommand, ActivateInvitation
from mi_conjunto.identity.application.authenticate import IsPlatformAdministrator
from mi_conjunto.identity.application.invite import Invite, InviteCommand
from mi_conjunto.identity.application.login import LoggedIn, Login, LoginRejected, LoginRejection
from mi_conjunto.identity.application.open_account import EmailAlreadyRegistered
from mi_conjunto.identity.application.sessions import (
    EndSession,
    IssuedRefreshToken,
    RefreshRejected,
    RefreshSession,
    Renewed,
    StartSession,
)
from mi_conjunto.identity.domain.access_token import AccessToken
from mi_conjunto.identity.domain.account import FULL_NAME_MAX_LENGTH, InvalidAccount
from mi_conjunto.identity.domain.invitation import InvalidInvitation
from mi_conjunto.identity.domain.password import WeakPassword
from mi_conjunto.identity.domain.refresh_token import TOKEN_LIFETIME
from mi_conjunto.shared.api import (
    AppClock,
    DbSession,
    ErrorResponse,
    UnprocessableResponse,
)

router = APIRouter(prefix="/identity", tags=["identity"])


class LoginRequest(BaseModel):
    email: EmailStr
    password: SecretStr


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


REFRESH_COOKIE = "refresh_token"
# The cookie is only sent to identity's own endpoints, never to the rest of the API.
REFRESH_COOKIE_PATH = "/identity"


class InviteRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=FULL_NAME_MAX_LENGTH)


class InvitationResponse(BaseModel):
    id: UUID
    email: str
    expires_at: datetime


class ActivateRequest(BaseModel):
    token: SecretStr
    password: SecretStr


class ActivatedAccountResponse(BaseModel):
    id: UUID
    email: str
    full_name: str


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
    ip = request.client.host if request.client else "unknown"
    use_case = Login(
        PostgresAccountRepository(session),
        services.hasher,
        services.tokens,
        PostgresLoginAttempts(session),
        clock,
    )
    outcome = use_case(body.email, body.password.get_secret_value(), ip)
    refresh: IssuedRefreshToken | None = None
    if isinstance(outcome, LoggedIn):
        refresh = StartSession(PostgresRefreshTokens(session), services.refresh_codec, clock)(
            outcome.account_id
        )
    # Committed before answering, so a failed attempt counts even when the answer is 401.
    session.commit()

    match outcome:
        case LoggedIn(token=AccessToken(value=token, expires_at=expires_at)):
            assert refresh is not None  # set above for every successful login
            _set_refresh_cookie(response, refresh)
            return TokenResponse(access_token=token, expires_in=_seconds(expires_at, clock.now()))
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


def _seconds(until: datetime, now: datetime) -> int:
    return int((until - now).total_seconds())


def _set_refresh_cookie(response: Response, token: IssuedRefreshToken) -> None:
    """`HttpOnly` so scripts never read it, `Secure`, and `SameSite=Strict` so another site's
    request never carries it (approved 2026-11-22)."""
    response.set_cookie(
        REFRESH_COOKIE,
        token.value,
        max_age=int(TOKEN_LIFETIME.total_seconds()),
        path=REFRESH_COOKIE_PATH,
        secure=True,
        httponly=True,
        samesite="strict",
    )


def _require_web_origin(request: Request, services: Services) -> None:
    """CSRF protection of the cookie endpoints: on top of `SameSite=Strict`, the request must
    say it comes from the web app's own origin. Browsers always send `Origin` on a POST."""
    allowed = urlsplit(services.web_base_url)
    # As a browser writes it: lower-case scheme and host, the port only when it is not default.
    port = allowed.port if allowed.port not in (None, 80, 443) else None
    origin = f"{allowed.scheme.lower()}://{(allowed.hostname or '').lower()}"
    if port is not None:
        origin += f":{port}"
    if request.headers.get("origin") != origin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Origin not allowed")


_ORIGIN_RESPONSE: dict[int | str, dict[str, object]] = {
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Origin not allowed"},
}


@router.post(
    "/token/refresh",
    responses={
        **_ORIGIN_RESPONSE,
        status.HTTP_401_UNAUTHORIZED: {
            "model": ErrorResponse,
            "description": "No valid session: log in again",
        },
    },
)
def refresh_token(
    request: Request,
    response: Response,
    session: DbSession,
    services: Services,
    clock: AppClock,
    token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> TokenResponse:
    """Renew the access token with the refresh cookie, which is replaced by a new one."""
    _require_web_origin(request, services)
    outcome: Renewed | RefreshRejected = RefreshRejected()
    if token:
        outcome = RefreshSession(
            PostgresAccountRepository(session),
            services.tokens,
            PostgresRefreshTokens(session),
            services.refresh_codec,
            clock,
        )(token)
    # Committed before answering: a copied token's revoked family must stay revoked.
    session.commit()
    match outcome:
        case Renewed(access=AccessToken(value=value, expires_at=expires_at), refresh=issued):
            _set_refresh_cookie(response, issued)
            return TokenResponse(access_token=value, expires_in=_seconds(expires_at, clock.now()))
        case RefreshRejected():
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Session expired")


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_ORIGIN_RESPONSE,
)
def logout(
    request: Request,
    response: Response,
    session: DbSession,
    services: Services,
    clock: AppClock,
    token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> None:
    """End the session: its refresh tokens stop working and the cookie is cleared."""
    _require_web_origin(request, services)
    if token:
        EndSession(PostgresRefreshTokens(session), services.refresh_codec, clock)(token)
        session.commit()
    response.delete_cookie(
        REFRESH_COOKIE, path=REFRESH_COOKIE_PATH, secure=True, httponly=True, samesite="strict"
    )


@router.post(
    "/invitations",
    status_code=status.HTTP_201_CREATED,
    responses={
        **PLATFORM_ADMINISTRATOR_RESPONSES,
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "That email already has an account",
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "model": UnprocessableResponse,
            "description": "Invalid email or name",
        },
    },
)
def invite(
    body: InviteRequest,
    _administrator: PlatformAdministratorId,
    session: DbSession,
    clock: AppClock,
) -> InvitationResponse:
    """Invite a person by email. The invitation is valid for 72 hours and replaces any open
    one for the same address; the email goes out through the job queue."""
    use_case = Invite(
        PostgresAccountRepository(session),
        PostgresInvitations(session),
        SharedInvitationEmailQueue(session),
        clock,
    )
    try:
        invitation = use_case(InviteCommand(email=body.email, full_name=body.full_name))
    except EmailAlreadyRegistered as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    except InvalidAccount as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    session.commit()
    return InvitationResponse(
        id=invitation.id, email=str(invitation.email), expires_at=invitation.expires_at
    )


@router.post(
    "/invitations/activate",
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "The invitation does not exist, was used or replaced, or has expired",
        },
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "That email already has an account",
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "model": UnprocessableResponse,
            "description": "The password does not meet the policy",
        },
    },
)
def activate_invitation(
    body: ActivateRequest, session: DbSession, services: Services, clock: AppClock
) -> ActivatedAccountResponse:
    """Open the account by choosing a password. An invitation works once."""
    try:
        invitation_id = services.invitation_tokens.read(body.token.get_secret_value())
        account = ActivateInvitation(
            PostgresInvitations(session),
            PostgresAccountRepository(session),
            services.hasher,
            clock,
        )(ActivateCommand(invitation_id, body.password.get_secret_value()))
    except InvalidInvitation as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Invitation not found") from error
    except EmailAlreadyRegistered as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    except WeakPassword as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    session.commit()
    return ActivatedAccountResponse(
        id=account.id, email=str(account.email), full_name=account.full_name
    )
