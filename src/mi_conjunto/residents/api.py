"""Public interface of residents: the only thing other modules may import.

- `PersonId`: a person of one community.
- `OwnerRemoved`: published in the transaction that closes an owner's relation with a unit;
  subscribe in `main.subscribe_reactions` to void what that owner created there.

More arrives with M8.2 and M8.5 (`Actor`, `CommunityAccess`, `has_unit_access`, `audience`,
`TenancyEnded`; see `CLAUDE.md`).
"""

from mi_conjunto.residents.domain.change_log import OwnerRemoved
from mi_conjunto.residents.domain.person import PersonId

__all__ = ["OwnerRemoved", "PersonId"]
