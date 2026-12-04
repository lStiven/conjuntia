"""Public interface of identity: the only thing other modules may import.

- `CurrentAccountId`: route parameter that authenticates the request (401 otherwise).
- `PlatformAdministratorId`: the same, and the caller must administer the platform (403).
- `active_account_email(session, account_id)`: the address of an active account, or `None`.
- `Email`: an address trimmed and in lower case (`Email.parse`), the form every module stores.
- `INVITATION_EMAIL`, `InvitationDirectory`, `PendingInvitation`: the job that asks for an
  invitation's email, and what a handler needs to write it (the address and the link).
- `PURGE_LOGIN_ATTEMPTS`, `PurgeLoginAttemptsHandler`, `PURGE_REFRESH_TOKENS`,
  `PurgeRefreshTokensHandler`: the recurring clean-up jobs and their handlers.
- `AUTHENTICATED_RESPONSES`, `PLATFORM_ADMINISTRATOR_RESPONSES`: those answers for a
  router's or route's `responses=`, so the OpenAPI contract declares them.
"""

from mi_conjunto.identity.adapters.contact import active_account_email
from mi_conjunto.identity.adapters.invitation_directory import (
    InvitationDirectory,
    PendingInvitation,
)
from mi_conjunto.identity.adapters.jobs import (
    INVITATION_EMAIL,
    PURGE_LOGIN_ATTEMPTS,
    PURGE_REFRESH_TOKENS,
    PurgeLoginAttemptsHandler,
    PurgeRefreshTokensHandler,
)
from mi_conjunto.identity.adapters.web import (
    AUTHENTICATED_RESPONSES,
    PLATFORM_ADMINISTRATOR_RESPONSES,
    CurrentAccountId,
    PlatformAdministratorId,
)
from mi_conjunto.identity.domain.account import AccountId, Email

__all__ = [
    "AUTHENTICATED_RESPONSES",
    "INVITATION_EMAIL",
    "PLATFORM_ADMINISTRATOR_RESPONSES",
    "PURGE_LOGIN_ATTEMPTS",
    "PURGE_REFRESH_TOKENS",
    "AccountId",
    "CurrentAccountId",
    "Email",
    "InvitationDirectory",
    "PendingInvitation",
    "PlatformAdministratorId",
    "PurgeLoginAttemptsHandler",
    "PurgeRefreshTokensHandler",
    "active_account_email",
]
