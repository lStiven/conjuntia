"""Who is calling: the FastAPI dependencies other modules' routes use through identity.api.

Every request reads the account (and, when asked, the platform administrator
grant) from the database: the token says who the user is, never what they may do.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from mi_conjunto.identity.adapters.argon2_hasher import Argon2PasswordHasher
from mi_conjunto.identity.adapters.invitation_tokens import InvitationTokens
from mi_conjunto.identity.adapters.jwt_tokens import JwtAccessTokens
from mi_conjunto.identity.adapters.postgres import (
    PostgresAccountRepository,
    PostgresPlatformAdministrators,
)
from mi_conjunto.identity.adapters.refresh_codec import RandomRefreshTokenCodec
from mi_conjunto.identity.application.authenticate import (
    Authenticate,
    IsPlatformAdministrator,
    NotAuthenticated,
)
from mi_conjunto.identity.application.ports import AccessTokens, PasswordHasher, RefreshTokenCodec
from mi_conjunto.identity.domain.account import Account, AccountId
from mi_conjunto.shared.api import AppClock, DbSession, ErrorResponse


@dataclass(frozen=True, slots=True)
class IdentityServices:
    """Built once at start-up by the composition root and kept in `app.state.identity`."""

    hasher: PasswordHasher
    tokens: AccessTokens
    invitation_tokens: InvitationTokens
    refresh_codec: RefreshTokenCodec
    # Where the web app lives: the only origin allowed to renew a session (CSRF), and the
    # base of the activation link.
    web_base_url: str

    @classmethod
    def build(
        cls, *, jwt_secret: str, invitation_secret: str, web_base_url: str
    ) -> IdentityServices:
        return cls(
            hasher=Argon2PasswordHasher(),
            tokens=JwtAccessTokens(jwt_secret),
            invitation_tokens=InvitationTokens.from_secret(invitation_secret),
            refresh_codec=RandomRefreshTokenCodec(),
            web_base_url=web_base_url,
        )


def identity_services(request: Request) -> IdentityServices:
    services: IdentityServices = request.app.state.identity
    return services


Services = Annotated[IdentityServices, Depends(identity_services)]

_bearer = HTTPBearer(auto_error=False)
_UNAUTHENTICATED = HTTPException(
    status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


def current_account(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: DbSession,
    services: Services,
    clock: AppClock,
) -> Account:
    if credentials is None:
        raise _UNAUTHENTICATED
    accounts = PostgresAccountRepository(session)
    try:
        return Authenticate(accounts, services.tokens, clock)(credentials.credentials)
    except NotAuthenticated as error:
        raise _UNAUTHENTICATED from error


CurrentAccount = Annotated[Account, Depends(current_account)]


def current_account_id(account: CurrentAccount) -> AccountId:
    return account.id


def platform_administrator(
    account: CurrentAccount, session: DbSession, clock: AppClock
) -> AccountId:
    is_administrator = IsPlatformAdministrator(PostgresPlatformAdministrators(session), clock)
    if not is_administrator(account.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Platform administrators only")
    return account.id


CurrentAccountId = Annotated[AccountId, Depends(current_account_id)]
PlatformAdministratorId = Annotated[AccountId, Depends(platform_administrator)]

# What these dependencies answer, for the routes' `responses=` (the OpenAPI contract).
AUTHENTICATED_RESPONSES: dict[int | str, dict[str, object]] = {
    status.HTTP_401_UNAUTHORIZED: {
        "model": ErrorResponse,
        "description": "Not authenticated",
        "headers": {"WWW-Authenticate": {"schema": {"type": "string"}}},
    },
}
PLATFORM_ADMINISTRATOR_RESPONSES: dict[int | str, dict[str, object]] = {
    **AUTHENTICATED_RESPONSES,
    status.HTTP_403_FORBIDDEN: {
        "model": ErrorResponse,
        "description": "Platform administrators only",
    },
}
