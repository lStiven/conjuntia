"""What `assemblies` asks of residents (M11.2, M11.3): whether a unit has an owner, whether a
person is a resident, and the lock on a person's row."""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session, sessionmaker
from tests.residents.integration.support import ADMIN, member, new_community, new_unit, people

from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.api import (
    PersonBusy,
    PersonId,
    is_resident,
    lock_person,
    unit_has_owner,
)
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock


def test_a_unit_has_an_owner_only_while_the_relation_is_in_force(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    owned = new_unit(session_factory, community, "101")
    empty = new_unit(session_factory, community, "102")
    _, owner = member(session_factory, open_account, clock, community, "owner@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, owned, owner, ADMIN)

    with session_factory() as session:
        set_community_context(session, community)
        now = clock.now()
        assert unit_has_owner(session, community, owned, now + timedelta(seconds=1))
        assert not unit_has_owner(session, community, empty, now)
        assert not unit_has_owner(session, community, owned, now - timedelta(days=1))  # before it


def test_a_resident_holds_some_relation_and_staff_without_a_unit_does_not(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community, "101")
    _, owner = member(session_factory, open_account, clock, community, "owner@example.com")
    _, staff = member(session_factory, open_account, clock, community, "staff@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, unit, owner, ADMIN)

    with session_factory() as session:
        set_community_context(session, community)
        later = clock.now() + timedelta(seconds=1)
        assert is_resident(session, community, owner, later)
        assert not is_resident(session, community, staff, later)
        assert not is_resident(session, community, PersonId(uuid4()), later)


def test_locking_a_person_answers_whether_they_exist_and_a_second_locker_waits_then_fails(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    _, person = member(session_factory, open_account, clock, community, "bea@example.com")
    held = threading.Event()
    release = threading.Event()

    def holder() -> None:
        with session_factory() as session:
            set_community_context(session, community)
            assert lock_person(session, community, person)
            held.set()
            release.wait(timeout=30)

    thread = threading.Thread(target=holder)
    thread.start()
    try:
        assert held.wait(timeout=10)
        with session_factory() as session:
            set_community_context(session, community)
            assert not lock_person(session, community, PersonId(uuid4()))  # not in the community
            with pytest.raises(PersonBusy):
                lock_person(session, community, person)  # waits its 5 seconds, then gives up
    finally:
        release.set()
        thread.join()
