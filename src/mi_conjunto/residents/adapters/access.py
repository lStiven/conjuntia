"""`CommunityAccess`: the route dependency of every `/communities/{community_id}/...` route.

The order is fixed and a test pins it (M8.2c):

1. authenticate: the account is read and must be active (401);
2. set `app.account_id`, transaction-local;
3. look the community up in `membership`; absent: 404, the answer of a community that does not
   exist (a platform administrator skips this and 5 while the community has no administrator;
   once it has one, the platform only reads, and a change needs a role of its own here);
4. set the community context from the same path parameter;
5. load, from what is valid at the request's instant, the person's roles and unit relations;
   no valid role and no valid relation: 404 (an expired tenant is no longer a member);
6. any of the route's permissions is missing: 403;
7. hand the handler an immutable `Actor`.

Every request reads PostgreSQL: a revocation or an expiry is effective at once (rule 6).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Path, Request, status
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

# The methods that change nothing: the only ones a platform administrator keeps once the
# community has an administrator.
_READS = frozenset({"GET", "HEAD", "OPTIONS"})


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


def community_access(  # noqa: C901 - debt from before C90 (2026-12-15)
    *permissions: Permission,
) -> Callable[[UUID, CurrentAccountId, DbSession, AppClock, Request], Iterator[Actor]]:
    def resolve(
        community_id: Annotated[UUID, Path()],
        account_id: CurrentAccountId,
        session: DbSession,
        clock: AppClock,
        request: Request,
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
                standings = PostgresStandings(session)
                read_only = platform and standings.has_administrator(community, now)
                if read_only and request.method not in _READS:
                    # The community has an administrator: a change needs a role of the
                    # platform account's own person here (author, 2026-12-15). It knows the
                    # community exists, so a refusal is 403, never 404.
                    person = PostgresMembershipRepository(session).person_of(account_id, community)
                    if person is None:
                        raise _forbidden()
                    platform = False
                if platform:
                    actor = Actor.platform(account_id, community, read_only=read_only)
                elif person is None:
                    raise _forbidden()  # unreachable: a member has a person; fail closed anyway
                else:
                    standing = standings.load(community, person, now)
                    if not standing.is_member:
                        raise _forbidden() if read_only else _not_found()
                    actor = Actor.member(account_id, community, standing)
                if not all(actor.has(permission) for permission in permissions):
                    raise _forbidden()
                yield actor
        finally:
            clear_account_context(session)

    return resolve


def CommunityAccess(*permissions: Permission) -> DependsMarker:
    """`actor: Annotated[Actor, CommunityAccess(Permission.UNITS_MANAGE)]`. With several, the
    actor needs all of them; with none, any member passes."""
    marker: DependsMarker = Depends(community_access(*permissions))
    return marker


def guard_for(permission: str | None) -> Callable[..., Caller]:
    """The real check behind a `shared.api.community_guard(permission)` of a module below
    `residents` (wired in `main.py`). An unknown permission name fails at start-up."""
    access = community_access(*([] if permission is None else [Permission(permission)]))

    # A default, not `Annotated[...]`: the annotation is a string here and `access` is local.
    def guard(actor: Actor = Depends(access)) -> Caller:  # noqa: B008
        return Caller(actor.account_id, actor.community_id, actor.is_platform)

    return guard
