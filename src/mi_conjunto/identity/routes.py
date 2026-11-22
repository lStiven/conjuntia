"""FastAPI endpoints of identity. They do not hang from a community: login comes first."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, SecretStr

from mi_conjunto.identity.adapters.postgres import (
    PostgresAccountRepository,
    PostgresLoginAttempts,
    PostgresPlatformAdministrators,
)
from mi_conjunto.identity.adapters.web import AUTHENTICATED_RESPONSES, CurrentAccount, Services
from mi_conjunto.identity.application.authenticate import IsPlatformAdministrator
from mi_conjunto.identity.application.login import Login, LoginRejected, LoginRejection
from mi_conjunto.identity.domain.access_token import AccessToken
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
    body: LoginRequest, request: Request, session: DbSession, services: Services, clock: AppClock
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
    # Committed before answering, so a failed attempt counts even when the answer is 401.
    session.commit()

    match outcome:
        case AccessToken(value=token, expires_at=expires_at):
            seconds = int((expires_at - clock.now()).total_seconds())
            return TokenResponse(access_token=token, expires_in=seconds)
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
