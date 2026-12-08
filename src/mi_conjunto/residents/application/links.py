"""Use cases that tie a person of a community to an identity account (M8.2b).

Linking writes the person's account and a `membership` row in the caller's transaction:
the membership is what lets the account find the community before any community context
exists. Nothing commits here.
"""

from __future__ import annotations

from uuid import UUID

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.application.ports import (
    AccountAlreadyLinked,
    MembershipRepository,
    PersonRepository,
)
from mi_conjunto.residents.domain.person import Person


class Links:
    def __init__(self, persons: PersonRepository, memberships: MembershipRepository) -> None:
        self._persons = persons
        self._memberships = memberships

    def link(self, person: Person, account_id: UUID) -> Person:
        """Raises `InvalidPerson` (a minor, or someone already linked) or
        `AccountAlreadyLinked`."""
        linked = person.linked(account_id)
        if not self._persons.link(linked):
            raise AccountAlreadyLinked("That account already has a person in this community")
        self._memberships.add(account_id, linked.community_id, linked.id)
        return linked

    def link_waiting(self, community_id: CommunityId, email: str, account_id: UUID) -> list[Person]:
        """Links everyone of the community waiting at `email` whom staff vouched for. One whose
        account already has a person here stays waiting: an activation must never fail because
        of it."""
        done: list[Person] = []
        for person in self._persons.waiting_for(community_id, email):
            try:
                done.append(self.link(person, account_id))
            except AccountAlreadyLinked:
                continue
        return done
