"""`CommunityAccess`: the route dependency of every `/communities/{community_id}/...` route.

The order is fixed and a test pins it (M8.2c):

1. authenticate: the account is read and must be active (401);
2. set `app.account_id`, transaction-local;
3. look the community up in `membership`; absent: 404, the answer of a community that does not
   exist (a platform administrator skips this and 5);
4. set the community context from the same path parameter;
5. load, from what is valid at the request's instant, the person's roles and unit relations;
   no valid role and no valid relation: 404 (an expired tenant is no longer a member);
6. the route's permission is missing: 403;
7. hand the handler an immutable `Actor`.

Every request reads PostgreSQL: a revocation or an expiry is effective at once (rule 6).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Path, status
from fastapi.params import Depends as DependsMarker

from mi_conjunto.communities.api import CommunityId, community_exists
from mi_conjunto.identity.api import (
    AUTHENTICATED_RESPONSES,
    CurrentAccountId,
    is_platform_administrator,
)
from mi_conjunto.residents.adapters.postgres_repositories import (
    PostgresMembershipRepository,
    PostgresStandings,
)
from mi_conjunto.residents.domain.actor import Actor
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.shared.api import (
    AppClock,
    Caller,
    DbSession,
    ErrorResponse,
    clear_account_context,
    in_community,
    set_account_context,
)


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail="Community not found")


def _forbidden() -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, detail="Not allowed in this community")


COMMUNITY_ACCESS_RESPONSES: dict[int | str, dict[str, object]] = {
    **AUTHENTICATED_RESPONSES,
    status.HTTP_403_FORBIDDEN: {
        "model": ErrorResponse,
        "description": "The account lacks the permission this route needs",
    },
    status.HTTP_404_NOT_FOUND: {
        "model": ErrorResponse,
        "description": "Community not found, or the account is not a member of it",
    },
}


def community_access(
    permission: Permission | None,
) -> Callable[[UUID, CurrentAccountId, DbSession, AppClock], Iterator[Actor]]:
    def resolve(
        community_id: Annotated[UUID, Path()],
        account_id: CurrentAccountId,
        session: DbSession,
        clock: AppClock,
    ) -> Iterator[Actor]:
        now = clock.now()
        community = CommunityId(community_id)
        set_account_context(session, account_id)
        try:
            platform = is_platform_administrator(session, account_id, now)
            person = None
            if platform:
                # No membership to vouch for the community: a typo must not write anywhere.
                if not community_exists(session, community):
                    raise _not_found()
            else:
                person = PostgresMembershipRepository(session).person_of(account_id, community)
                if person is None:
                    raise _not_found()
            with in_community(session, community_id):
                if person is None:
                    actor = Actor.platform(account_id, community)
                else:
                    standing = PostgresStandings(session).load(community, person, now)
                    if not standing.is_member:
                        raise _not_found()
                    actor = Actor.member(account_id, community, standing)
                if permission is not None and not actor.has(permission):
                    raise _forbidden()
                yield actor
        finally:
            clear_account_context(session)

    return resolve


def CommunityAccess(permission: Permission | None = None) -> DependsMarker:
    """`actor: Annotated[Actor, CommunityAccess(Permission.UNITS_MANAGE)]`. `None`: any member."""
    marker: DependsMarker = Depends(community_access(permission))
    return marker


def guard_for(permission: str | None) -> Callable[..., Caller]:
    """The real check behind a `shared.api.community_guard(permission)` of a module below
    `residents` (wired in `main.py`). An unknown permission name fails at start-up."""
    access = community_access(None if permission is None else Permission(permission))

    # A default, not `Annotated[...]`: the annotation is a string here and `access` is local.
    def guard(actor: Actor = Depends(access)) -> Caller:  # noqa: B008
        return Caller(actor.account_id, actor.community_id, actor.is_platform)

    return guard
