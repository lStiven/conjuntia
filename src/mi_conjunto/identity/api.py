"""Public interface of identity: the only thing other modules may import.

- `CurrentAccountId`: route parameter that authenticates the request (401 otherwise).
- `PlatformAdministratorId`: the same, and the caller must administer the platform (403).
- `active_account_email(session, account_id)`: the address of an active account, or `None`.
- `AUTHENTICATED_RESPONSES`, `PLATFORM_ADMINISTRATOR_RESPONSES`: those answers for a
  router's or route's `responses=`, so the OpenAPI contract declares them.
"""

from mi_conjunto.identity.adapters.contact import active_account_email
from mi_conjunto.identity.adapters.web import (
    AUTHENTICATED_RESPONSES,
    PLATFORM_ADMINISTRATOR_RESPONSES,
    CurrentAccountId,
    PlatformAdministratorId,
)
from mi_conjunto.identity.domain.account import AccountId

__all__ = [
    "AUTHENTICATED_RESPONSES",
    "PLATFORM_ADMINISTRATOR_RESPONSES",
    "AccountId",
    "CurrentAccountId",
    "PlatformAdministratorId",
    "active_account_email",
]
