"""Public interface of identity: the only thing other modules may import.

- `CurrentAccountId`: route parameter that authenticates the request (401 otherwise).
- `PlatformAdministratorId`: the same, and the caller must administer the platform (403).
- `active_account_email(session, account_id)`: the address of an active account, or `None`.
- `account_id_for_email(session, email)`: the id of the active account with that address, or
  `None`. Only a caller that is an authenticated administrator may expose the answer.
- `invite_account(session, clock, email=, full_name=, community_id=)`: invites an address from
  inside a community (the email is that community's job); the caller holds the address lock.
- `is_platform_administrator(session, account_id, at)`: whether the account holds an open
  platform-administrator grant (`residents` gives them every staff permission in any community).
- `lock_address(session, email)`: until the transaction ends, work on that address takes turns
  (invitations, the activation that opens its account, `residents` registering a person at it).
- `InvitationActivated`: internal event published when an invitation opens an account.
- `Email`: an address trimmed and in lower case (`Email.parse`), the form every module stores.
- `INVITATION_EMAIL`, `InvitationDirectory`, `PendingInvitation`: the job that asks for an
  invitation's email, and what a handler needs to write it (the address and the link).
- `PURGE_LOGIN_ATTEMPTS`, `PurgeLoginAttemptsHandler`, `PURGE_REFRESH_TOKENS`,
  `PurgeRefreshTokensHandler`: the recurring clean-up jobs and their handlers.
- `AUTHENTICATED_RESPONSES`, `PLATFORM_ADMINISTRATOR_RESPONSES`: those answers for a
  router's or route's `responses=`, so the OpenAPI contract declares them.
"""

from mi_conjunto.identity.adapters.contact import (
    account_id_for_email,
    active_account_email,
    is_platform_administrator,
)
from mi_conjunto.identity.adapters.invitation_directory import (
    InvitationDirectory,
    PendingInvitation,
)
from mi_conjunto.identity.adapters.inviting import invite_account
from mi_conjunto.identity.adapters.jobs import (
    INVITATION_EMAIL,
    PURGE_LOGIN_ATTEMPTS,
    PURGE_REFRESH_TOKENS,
    PurgeLoginAttemptsHandler,
    PurgeRefreshTokensHandler,
)
from mi_conjunto.identity.adapters.postgres import lock_address
from mi_conjunto.identity.adapters.web import (
    AUTHENTICATED_RESPONSES,
    PLATFORM_ADMINISTRATOR_RESPONSES,
    CurrentAccountId,
    PlatformAdministratorId,
)
from mi_conjunto.identity.application.open_account import EmailAlreadyRegistered
from mi_conjunto.identity.domain.account import AccountId, Email
from mi_conjunto.identity.domain.invitation import InvitationActivated, InvitationRefused

__all__ = [
    "AUTHENTICATED_RESPONSES",
    "INVITATION_EMAIL",
    "PLATFORM_ADMINISTRATOR_RESPONSES",
    "PURGE_LOGIN_ATTEMPTS",
    "PURGE_REFRESH_TOKENS",
    "AccountId",
    "CurrentAccountId",
    "Email",
    "EmailAlreadyRegistered",
    "InvitationActivated",
    "InvitationDirectory",
    "InvitationRefused",
    "PendingInvitation",
    "PlatformAdministratorId",
    "PurgeLoginAttemptsHandler",
    "PurgeRefreshTokensHandler",
    "account_id_for_email",
    "active_account_email",
    "invite_account",
    "is_platform_administrator",
    "lock_address",
]
