"""Use case: complete the link of a person who is waiting for an account (M8.3).

A person registered with an address that had no account waits. A community administrator
(`units.manage`, who may know whether an address has an account) asks to finish it: the
account exists now, so the person is linked at once; otherwise an invitation goes out. The
address lock is taken first, like registration and activation, so an activation that happens
meanwhile is never missed. Nothing commits here.
"""

from __future__ import annotations

from enum import StrEnum

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.application.links import Links
from mi_conjunto.residents.application.ports import (
    AccountDirectory,
    Inviter,
    NothingToComplete,
    PersonNotFound,
    PersonRepository,
)
from mi_conjunto.residents.domain.person import PersonId


class Completion(StrEnum):
    LINKED = "linked"
    INVITED = "invited"


class CompleteLink:
    def __init__(
        self,
        persons: PersonRepository,
        accounts: AccountDirectory,
        links: Links,
        inviter: Inviter,
    ) -> None:
        self._persons = persons
        self._accounts = accounts
        self._links = links
        self._inviter = inviter

    def __call__(self, community_id: CommunityId, person_id: PersonId) -> Completion:
        """Raises `PersonNotFound`, `NothingToComplete` or `AccountAlreadyLinked`."""
        person = self._persons.get(community_id, person_id)
        if person is None:
            raise PersonNotFound("No such person in this community")
        if person.account_id is not None or person.invited_email is None:
            raise NothingToComplete("The person has no address waiting for an account")
        address = person.invited_email
        self._accounts.lock(address)
        # Staff asking for this vouches for the address: its activation links the person.
        self._persons.vouch(community_id, person_id)
        # An activation that held the lock may have linked the person meanwhile.
        person = self._persons.get(community_id, person_id) or person
        if person.account_id is not None:
            raise NothingToComplete("The person has no address waiting for an account")
        account_id = self._accounts.id_for_email(address)
        if account_id is not None:
            self._links.link(person, account_id)
            return Completion.LINKED
        self._inviter.invite(address, person.full_name, community_id)
        return Completion.INVITED
