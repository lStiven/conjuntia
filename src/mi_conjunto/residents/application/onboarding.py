"""Use case: the community's first administrator (M8.2c).

Only the platform creates it (a community has no administrator yet to do it). The address
must already have an account: the platform invites it first (`POST /identity/invitations`), so
the person is linked at once and can hold the role (only a person with an account does).
Nothing commits here: when it raises, the route has written nothing.
"""

from __future__ import annotations

from uuid import UUID

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.application.people import People
from mi_conjunto.residents.application.ports import NoAccountForAddress
from mi_conjunto.residents.application.roles import Roles
from mi_conjunto.residents.domain.person import DocumentType, Person
from mi_conjunto.residents.domain.roles import ADMINISTRATOR, Grantor, RoleAssignment


class Onboarding:
    def __init__(self, people: People, roles: Roles) -> None:
        self._people = people
        self._roles = roles

    def first_administrator(
        self,
        community_id: CommunityId,
        grantor: Grantor,
        by: UUID,
        *,
        full_name: str,
        document_type: DocumentType,
        document_number: str,
        email: str,
    ) -> tuple[Person, RoleAssignment]:
        """Raises `InvalidPerson`, `DuplicateDocument`, `NoAccountForAddress`,
        `AccountAlreadyLinked` or a role error, `RoleForbidden` among them when the address is
        the platform account's own (nobody assigns a role to themselves, judged by account)."""
        person = self._people.register_person(
            community_id,
            by,
            full_name=full_name,
            document_type=document_type,
            document_number=document_number,
            is_minor=False,
            email=email,
            link_account=True,  # the platform may know whether an address has an account
        )
        if person.account_id is None:
            raise NoAccountForAddress("That address has no account yet: invite it first")
        administrator = self._roles.seed_system_roles(community_id)[ADMINISTRATOR]
        assignment = self._roles.assign(community_id, grantor, person.id, administrator.id, None)
        return person, assignment
