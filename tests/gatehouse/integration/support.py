"""Setup shared by gatehouse's integration tests: a community with a unit, its owner, a
household member and a guard, all with accounts."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.orm import Session, sessionmaker
from tests.residents.integration.support import (
    ADMIN,
    GRANTOR,
    member,
    new_community,
    new_unit,
    people,
    roles,
)

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.adapters.postgres_repositories import (
    PostgresPassRepository,
    PostgresQrRepository,
)
from mi_conjunto.gatehouse.application.short_codes import UnitShortCodes
from mi_conjunto.gatehouse.domain.tokens import GatehouseKeys
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.domain.person import PersonId
from mi_conjunto.residents.domain.roles import GUARD
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

OWNER = "owner@example.com"
HOUSEHOLD = "household@example.com"
GUARD_EMAIL = "guard@example.com"
KEYS = GatehouseKeys.derive("k" * 40)


@dataclass(frozen=True)
class Building:
    community: CommunityId
    unit: UnitId
    owner: PersonId
    household: PersonId
    guard: PersonId


def _tag(email: str, tag: str) -> str:
    return email.replace("@", f"{tag}@")


def build(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
    *,
    nit: str = "900123456-8",
    number: str = "101",
    tag: str = "",
) -> Building:
    community = new_community(session_factory, nit)
    unit = new_unit(session_factory, community, number)
    _, owner = member(session_factory, open_account, clock, community, _tag(OWNER, tag))
    _, household = member(session_factory, open_account, clock, community, _tag(HOUSEHOLD, tag))
    _, guard = member(session_factory, open_account, clock, community, _tag(GUARD_EMAIL, tag))
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session, clock)
        use.register_owner(community, unit, owner, ADMIN)
        use.register_household(community, unit, household, sponsor_id=owner, by=ADMIN)
        guard_role = roles(session, clock).seed_system_roles(community)[GUARD]
        roles(session, clock).assign(community, GRANTOR, guard, guard_role.id, None)
    return Building(community, unit, owner, household, guard)


def day(clock: ManualClock, ahead: int = 0) -> str:
    from mi_conjunto.shared.api import local_date

    return (local_date(clock.now()) + timedelta(days=ahead)).isoformat()


def short_codes(session: Session) -> UnitShortCodes:
    return UnitShortCodes(PostgresQrRepository(session), PostgresPassRepository(session), KEYS)
