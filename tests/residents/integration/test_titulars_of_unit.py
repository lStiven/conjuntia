"""`titulars_of_unit`: who a unit's notices go to. Owners and tenants in force, never household,
never an ended relation, each person once."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

from sqlalchemy.orm import Session, sessionmaker
from tests.residents.integration.support import (
    ADMIN,
    member,
    new_community,
    new_unit,
    people,
)

from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.api import titulars_of_unit
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock, local_date


def test_the_titulars_are_the_owners_and_tenants_in_force(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community, "101")
    other_unit = new_unit(session_factory, community, "102")
    _, owner = member(session_factory, open_account, clock, community, "owner@example.com")
    _, tenant = member(session_factory, open_account, clock, community, "tenant@example.com")
    _, household = member(session_factory, open_account, clock, community, "house@example.com")
    _, elsewhere = member(session_factory, open_account, clock, community, "else@example.com")
    today = local_date(clock.now())
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session, clock)
        use.register_owner(community, unit, owner, ADMIN)
        use.register_tenant(
            community,
            unit,
            tenant,
            owner_id=owner,
            start=today,
            end=today + timedelta(days=2),
            by=ADMIN,
        )
        use.register_household(community, unit, household, sponsor_id=tenant, by=ADMIN)
        use.register_owner(community, other_unit, elsewhere, ADMIN)

    def titulars() -> list[object]:
        with session_factory() as session:
            set_community_context(session, community)
            return list(titulars_of_unit(session, community, unit, clock.now()))

    assert sorted(titulars(), key=str) == sorted([owner, tenant], key=str)  # no household
    clock.advance(timedelta(days=3))  # the tenancy ended
    assert titulars() == [owner]
    with session_factory() as session:
        set_community_context(session, community)
        assert titulars_of_unit(session, community, other_unit, clock.now()) == [elsewhere]
