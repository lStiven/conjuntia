"""Use case: list every community of the platform (platform administrators only).

The permission check belongs to the route. It reads only the global `community` table.
"""

from __future__ import annotations

from mi_conjunto.communities.application.ports import CommunityCatalog
from mi_conjunto.communities.domain.community import Community


class ListCommunities:
    def __init__(self, communities: CommunityCatalog) -> None:
        self._communities = communities

    def __call__(self) -> list[Community]:
        return self._communities.all()
