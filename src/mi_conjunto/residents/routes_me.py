"""`GET /me/communities`: the communities the signed-in account belongs to, for the picker.

It is outside `/communities/{community_id}` on purpose: it runs before any community is chosen,
so it reads `membership` through its `by_account` policy (the account context is set, the
community one is not). A former tenant still sees the community's name; entering it answers
404 (approved, `CLAUDE.md`). Nothing but ids and names comes back.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from mi_conjunto.communities.api import community_names
from mi_conjunto.identity.api import AUTHENTICATED_RESPONSES, CurrentAccountId
from mi_conjunto.residents.adapters.postgres_repositories import PostgresMembershipRepository
from mi_conjunto.shared.api import DbSession, clear_account_context, set_account_context

router = APIRouter(tags=["residents"])


class MyCommunity(BaseModel):
    community_id: UUID
    name: str
    person_id: UUID


class MyCommunities(BaseModel):
    communities: list[MyCommunity]


@router.get("/me/communities", responses=AUTHENTICATED_RESPONSES)
def my_communities(account_id: CurrentAccountId, session: DbSession) -> MyCommunities:
    set_account_context(session, account_id)
    try:
        memberships = PostgresMembershipRepository(session).communities_of(account_id)
    finally:
        clear_account_context(session)
    names = community_names(session, [community for community, _ in memberships])
    return MyCommunities(
        communities=sorted(
            (
                MyCommunity(community_id=community, name=names[community], person_id=person)
                for community, person in memberships
                if community in names
            ),
            key=lambda item: (item.name, item.community_id),
        )
    )
