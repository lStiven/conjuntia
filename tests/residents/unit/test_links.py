"""Linking a person to an account: at registration when the address already has one, and
when an invitation is activated (M8.2b)."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.application.links import Links
from mi_conjunto.residents.application.ports import AccountAlreadyLinked, PersonSummary
from mi_conjunto.residents.domain.person import (
    Document,
    DocumentType,
    InvalidPerson,
    Person,
    PersonId,
)

COMMUNITY = CommunityId(uuid4())
NOW = datetime(2026, 3, 2, 15, tzinfo=UTC)


def person(
    email: str | None = "ana@example.com", minor: bool = False, vouched: bool = True
) -> Person:
    """`vouched`: staff registered the address, so an activation links the person."""
    return Person(
        id=PersonId(uuid4()),
        community_id=COMMUNITY,
        full_name="Ana Gómez",
        document=None if minor else Document(DocumentType.CC, "1234567"),
        is_minor=minor,
        invited_email=None if minor else email,
        created_at=NOW,
        link_on_activation=vouched,
    )


class FakePersons:
    def __init__(self, *people: Person) -> None:
        self.people = {p.id: p for p in people}

    def add(self, person: Person) -> bool:
        raise NotImplementedError

    def get(self, community_id: CommunityId, person_id: PersonId) -> Person | None:
        raise NotImplementedError

    def names(
        self, community_id: CommunityId, person_ids: Collection[PersonId]
    ) -> dict[PersonId, str]:
        raise NotImplementedError

    def names_by_account(
        self, community_id: CommunityId, account_ids: Collection[UUID]
    ) -> dict[UUID, str]:
        raise NotImplementedError

    def summaries(
        self, community_id: CommunityId, person_ids: Collection[PersonId]
    ) -> dict[PersonId, PersonSummary]:
        raise NotImplementedError

    def page(
        self,
        community_id: CommunityId,
        *,
        search: str | None,
        with_account: bool | None,
        limit: int,
        offset: int,
    ) -> tuple[list[PersonSummary], int]:
        raise NotImplementedError

    def count_minors(self, community_id: CommunityId) -> int:
        raise NotImplementedError

    def link(self, person: Person) -> bool:
        taken = any(
            p.account_id == person.account_id for p in self.people.values() if p.id != person.id
        )
        if taken:
            return False
        self.people[person.id] = person
        return True

    def waiting_for(self, community_id: CommunityId, email: str) -> list[Person]:
        return [
            p for p in self.people.values() if p.invited_email == email and p.link_on_activation
        ]

    def vouch(self, community_id: CommunityId, person_id: PersonId) -> None:
        self.people[person_id] = replace(self.people[person_id], link_on_activation=True)


class FakeMemberships:
    def __init__(self) -> None:
        self.rows: list[tuple[UUID, CommunityId, PersonId]] = []

    def add(self, account_id: UUID, community_id: CommunityId, person_id: PersonId) -> None:
        self.rows.append((account_id, community_id, person_id))


def build(*people: Person) -> tuple[Links, FakePersons, FakeMemberships]:
    persons, memberships = FakePersons(*people), FakeMemberships()
    return Links(persons, memberships), persons, memberships


def test_linking_sets_the_account_clears_the_address_and_writes_the_membership() -> None:
    waiting = person()
    links, persons, memberships = build(waiting)
    account = uuid4()

    linked = links.link(waiting, account)

    assert linked.account_id == account and linked.invited_email is None
    assert persons.people[waiting.id] == linked
    assert memberships.rows == [(account, COMMUNITY, waiting.id)]


def test_a_minor_cannot_be_linked() -> None:
    links, _, memberships = build()
    with pytest.raises(InvalidPerson):
        links.link(person(minor=True), uuid4())
    assert memberships.rows == []


def test_a_person_already_linked_is_not_linked_again() -> None:
    waiting = person()
    links, _, _ = build(waiting)
    linked = links.link(waiting, uuid4())
    with pytest.raises(InvalidPerson):
        links.link(linked, uuid4())


def test_an_account_has_one_person_per_community() -> None:
    first, second = person("a@example.com"), person("b@example.com")
    links, _, memberships = build(first, second)
    account = uuid4()
    links.link(first, account)

    with pytest.raises(AccountAlreadyLinked):
        links.link(second, account)

    assert len(memberships.rows) == 1


def test_an_activation_links_everyone_waiting_for_that_address_and_nobody_else() -> None:
    ana, other = person("ana@example.com"), person("bea@example.com")
    links, persons, memberships = build(ana, other)
    account = uuid4()

    done = links.link_waiting(COMMUNITY, "ana@example.com", account)

    assert [p.id for p in done] == [ana.id]
    assert persons.people[other.id].account_id is None
    assert memberships.rows == [(account, COMMUNITY, ana.id)]


def test_an_activation_never_links_a_person_staff_did_not_vouch_for() -> None:
    """A resident's registration only leaves the address waiting: the neighbour who activates
    it is not attached to someone a resident made up."""
    unvouched = person("ana@example.com", vouched=False)
    links, persons, memberships = build(unvouched)

    done = links.link_waiting(COMMUNITY, "ana@example.com", uuid4())

    assert done == [] and memberships.rows == []
    assert persons.people[unvouched.id].account_id is None


def test_an_activation_leaves_waiting_a_person_whose_account_is_already_linked_here() -> None:
    first, second = person("a@example.com"), person("ana@example.com")
    links, persons, _ = build(first, second)
    account = uuid4()
    links.link(first, account)

    assert links.link_waiting(COMMUNITY, "ana@example.com", account) == []
    assert persons.people[second.id].invited_email == "ana@example.com"
