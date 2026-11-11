"""Public interface of identity: the only thing other modules may import.

- `CurrentAccountId`: route parameter that authenticates the request (401 otherwise).
- `PlatformAdministratorId`: the same, and the caller must administer the platform (403).
"""

from mi_conjunto.identity.adapters.web import CurrentAccountId, PlatformAdministratorId
from mi_conjunto.identity.domain.account import AccountId

__all__ = ["AccountId", "CurrentAccountId", "PlatformAdministratorId"]
