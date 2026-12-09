"""`audience`: who a notice of meeting goes to. The owners in force, in unit order, each once."""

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
from mi_conjunto.residents.api import audience
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock, local_date


def test_the_audience_is_the_owners_in_unit_order_each_once(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    u10 = new_unit(session_factory, community, "10")
    u2 = new_unit(session_factory, community, "2")
    u3 = new_unit(session_factory, community, "3")
    _, first = member(session_factory, open_account, clock, community, "first@example.com")
    _, second = member(session_factory, open_account, clock, community, "second@example.com")
    _, both = member(session_factory, open_account, clock, community, "both@example.com")
    _, tenant = member(session_factory, open_account, clock, community, "tenant@example.com")
    today = local_date(clock.now())
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session, clock)
        use.register_owner(community, u10, first, ADMIN)
        use.register_owner(community, u2, second, ADMIN)
        use.register_owner(community, u3, both, ADMIN)
        use.register_owner(community, u10, both, ADMIN)  # a second unit: counted once
        use.register_tenant(
            community,
            u3,
            tenant,
            owner_id=both,
            start=today,
            end=today + timedelta(days=30),
            by=ADMIN,
        )

    with session_factory() as session:
        set_community_context(session, community)
        found = audience(session, community, clock.now())

    # Unit 2, then 3, then 10 (a number, not text: "10" is after "3"); a tenant is not an owner.
    assert found == [second, both, first]


def test_an_owner_whose_relation_ended_is_no_longer_in_the_audience(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community, "1")
    _, owner = member(session_factory, open_account, clock, community, "owner@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session, clock)
        ownership = use.register_owner(community, unit, owner, ADMIN)
    clock.advance(timedelta(days=1))
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).close(community, unit, ownership.id, ADMIN)
    clock.advance(timedelta(minutes=1))

    with session_factory() as session:
        set_community_context(session, community)
        assert audience(session, community, clock.now()) == []
        # Before it ended, the same person was in it: history is closed, not deleted.
        assert audience(session, community, clock.now() - timedelta(days=1)) == [owner]


def test_another_communitys_owners_are_not_in_the_audience(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    here = new_community(session_factory)
    there = new_community(session_factory, nit="900123457-5")
    unit = new_unit(session_factory, there, "1")
    _, stranger = member(session_factory, open_account, clock, there, "stranger@example.com")
    with session_factory.begin() as session:
        set_community_context(session, there)
        people(session, clock).register_owner(there, unit, stranger, ADMIN)

    with session_factory() as session:
        set_community_context(session, here)
        assert audience(session, here, clock.now()) == []


def test_the_audience_is_ordered_by_tower_before_unit_number(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    placed = [("Torre 10", "1"), ("Torre 2", "5"), ("Torre 2", "1")]
    owners = []
    for index, (tower, number) in enumerate(placed):
        unit = new_unit(session_factory, community, number, tower)
        _, owner = member(session_factory, open_account, clock, community, f"o{index}@example.com")
        owners.append(owner)
        with session_factory.begin() as session:
            set_community_context(session, community)
            people(session, clock).register_owner(community, unit, owner, ADMIN)

    with session_factory() as session:
        set_community_context(session, community)
        found = audience(session, community, clock.now())

    # Torre 2 before Torre 10 (a number, not text), and inside a tower by unit number.
    assert found == [owners[2], owners[1], owners[0]]
