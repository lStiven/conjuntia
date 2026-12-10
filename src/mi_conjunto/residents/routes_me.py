"""`GET /me/communities` and `GET /communities/{community_id}/me`: the picker and the standing.

`GET /me/communities`: the communities the signed-in account belongs to, for the picker.

It is outside `/communities/{community_id}` on purpose: it runs before any community is chosen,
so it reads `membership` through its `by_account` policy (the account context is set, the
community one is not). A former tenant still sees the community's name; entering it answers
404 (approved, `CLAUDE.md`). Nothing but ids and names comes back.

`GET /communities/{community_id}/me`: what the caller holds in that community, so the web app
shows only the sections they can enter. A convenience for the UI: every route still checks
permissions and capabilities itself. Technical decision of 2026-12-10, see `CLAUDE.md`.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from mi_conjunto.communities.api import community_names
from mi_conjunto.identity.api import AUTHENTICATED_RESPONSES, CurrentAccountId
from mi_conjunto.residents.adapters.access import COMMUNITY_ACCESS_RESPONSES, CommunityAccess
from mi_conjunto.residents.adapters.postgres_repositories import PostgresMembershipRepository
from mi_conjunto.residents.domain.actor import Actor
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.relations import RelationKind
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


class MyRelation(BaseModel):
    unit_id: UUID
    kind: RelationKind


class MyStanding(BaseModel):
    """`person_id` is null for a platform administrator, who holds every staff permission and
    no relation to a unit."""

    person_id: UUID | None
    is_platform_administrator: bool
    permissions: list[Permission]
    relations: list[MyRelation]


@router.get("/communities/{community_id}/me", responses=COMMUNITY_ACCESS_RESPONSES)
def my_standing(actor: Annotated[Actor, CommunityAccess()]) -> MyStanding:
    return MyStanding(
        person_id=actor.person_id,
        is_platform_administrator=actor.is_platform,
        permissions=sorted(actor.permissions),
        relations=[
            MyRelation(unit_id=relation.unit_id, kind=relation.kind)
            for relation in sorted(actor.relations, key=lambda r: (str(r.unit_id), r.kind))
        ],
    )
