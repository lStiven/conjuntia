"""`relation_started` and `adults_of_unit`: where a reader's view of a unit's history starts and
who the gate may name. Adults only, relations in force only, nothing else about them."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker
from tests.residents.integration.support import (
    ADMIN,
    member,
    new_community,
    new_unit,
    people,
    register,
)

from mi_conjunto.communities.api import UnitId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.api import PersonId, UnitAdult, adults_of_unit, relation_started
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock, local_date


def test_a_relation_starts_the_history_a_person_may_read_and_an_ended_one_gives_none(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community, "101")
    _, owner = member(session_factory, open_account, clock, community, "owner@example.com")
    _, tenant = member(session_factory, open_account, clock, community, "tenant@example.com")
    _, stranger = member(session_factory, open_account, clock, community, "other@example.com")
    began = clock.now()
    today = local_date(began)
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session, clock)
        use.register_owner(community, unit, owner, ADMIN)
        use.register_tenant(
            community,
            unit,
            tenant,
            owner_id=owner,
            start=today + timedelta(days=1),
            end=today + timedelta(days=3),
            by=ADMIN,
        )

    def started(person: PersonId, at: datetime) -> datetime | None:
        with session_factory() as session:
            set_community_context(session, community)
            return relation_started(session, community, person, unit, at)

    assert started(owner, began) == began
    assert started(tenant, began) is None  # not started yet: nothing in force
    assert started(stranger, began) is None
    later = began + timedelta(days=2)
    tenancy = started(tenant, later)
    assert tenancy is not None and tenancy > began  # the tenant's own start, not the owner's
    assert started(tenant, began + timedelta(days=4)) is None  # the tenancy ended


def test_the_gate_names_only_the_adults_related_to_the_unit_now(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community, "101")
    other = new_unit(session_factory, community, "102")
    _, owner = member(session_factory, open_account, clock, community, "owner@example.com")
    _, tenant = member(session_factory, open_account, clock, community, "tenant@example.com")
    child = register(session_factory, community, minor=True)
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
        use.register_household(community, unit, child.id, sponsor_id=tenant, by=ADMIN)

    def adults(unit_id: UnitId) -> list[UnitAdult]:
        with session_factory() as session:
            set_community_context(session, community)
            return adults_of_unit(session, community, unit_id, clock.now())

    now = adults(unit)
    assert {adult.person_id for adult in now} == {owner, tenant}  # the minor is never listed
    assert all(adult.full_name for adult in now)
    assert [adult.full_name for adult in now] == sorted(adult.full_name for adult in now)
    assert adults(other) == []
    clock.advance(timedelta(days=3))  # the tenancy and the child's relation ended
    assert [adult.person_id for adult in adults(unit)] == [owner]


def test_only_owners_and_tenants_of_that_very_unit_are_its_titulars(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    leased = new_unit(session_factory, community, "101")
    home = new_unit(session_factory, community, "102")
    _, owner = member(session_factory, open_account, clock, community, "owner@example.com")
    _, tenant = member(session_factory, open_account, clock, community, "tenant@example.com")
    _, relative = member(session_factory, open_account, clock, community, "relative@example.com")
    today = local_date(clock.now())
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session, clock)
        use.register_owner(community, leased, owner, ADMIN)
        use.register_tenant(
            community,
            leased,
            tenant,
            owner_id=owner,
            start=today,
            end=today + timedelta(days=2),
            by=ADMIN,
        )
        # The relative owns the other unit, where the tenant is only a member of the household.
        use.register_household(community, leased, relative, sponsor_id=tenant, by=ADMIN)
        use.register_owner(community, home, relative, ADMIN)
        use.register_household(community, home, tenant, sponsor_id=relative, by=ADMIN)

    def titulars(unit_id: UnitId) -> dict[PersonId, bool]:
        with session_factory() as session:
            set_community_context(session, community)
            found = adults_of_unit(session, community, unit_id, clock.now())
            return {adult.person_id: adult.is_titular for adult in found}

    assert titulars(leased) == {owner: True, tenant: True, relative: False}
    assert titulars(home) == {relative: True, tenant: False}
