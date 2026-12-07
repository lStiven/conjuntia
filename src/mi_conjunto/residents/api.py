"""Public interface of residents: the only thing other modules may import.

- `PersonId`: a person of one community.
- `Permission`: the catalogue of staff permissions (roles carry these and nothing else).
- `Capability`: what a relation with a unit lets a person do (a fixed matrix, not roles).
- `Actor`: who acts in a community, resolved per request and immutable: `has(permission)`,
  `can(capability, unit_id)`.
- `CommunityAccess(permission)`: the route dependency of every `/communities/{community_id}/...`
  route (`actor: Annotated[Actor, CommunityAccess(Permission.UNITS_MANAGE)]`; no argument: any
  member). `COMMUNITY_ACCESS_RESPONSES` is what it answers, for `responses=`.
- `guard_for(permission)`: the real check behind `shared.api.community_guard` for modules below
  `residents` (wired in `main.py`).
- `OwnerRemoved`: published in the transaction that closes an owner's relation with a unit;
  subscribe in `main.subscribe_reactions` to void what that owner created there.

More arrives with M8.5 (`has_unit_access`, `audience`, `TenancyEnded`; see `CLAUDE.md`).
"""

from mi_conjunto.residents.adapters.access import (
    COMMUNITY_ACCESS_RESPONSES,
    CommunityAccess,
    guard_for,
)
from mi_conjunto.residents.domain.actor import Actor
from mi_conjunto.residents.domain.capabilities import Capability
from mi_conjunto.residents.domain.change_log import OwnerRemoved
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.person import PersonId

__all__ = [
    "COMMUNITY_ACCESS_RESPONSES",
    "Actor",
    "Capability",
    "CommunityAccess",
    "OwnerRemoved",
    "Permission",
    "PersonId",
    "guard_for",
]
