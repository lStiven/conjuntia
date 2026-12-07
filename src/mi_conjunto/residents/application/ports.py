"""What the use cases of residents need from the outside."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from mi_conjunto.communities.api import CommunityId, CommunityRules, UnitId
from mi_conjunto.residents.domain.change_log import ChangeLogEntry
from mi_conjunto.residents.domain.person import Person, PersonId
from mi_conjunto.residents.domain.relations import Relation
from mi_conjunto.shared.api import DomainError


class DuplicateDocument(DomainError):
    """A person with that document is already registered in the community: 409."""


class UnitNotFound(DomainError):
    """The unit does not exist in this community (or is another community's): 404."""


class PersonRepository(Protocol):
    def add(self, person: Person) -> bool:
        """`False` if the document is already registered in the community."""
        ...

    def get(self, community_id: CommunityId, person_id: PersonId) -> Person | None: ...


class RelationRepository(Protocol):
    def lock_unit(self, community_id: CommunityId, unit_id: UnitId) -> bool:
        """Until the transaction ends; `False` if the unit is not in the community."""
        ...

    def not_ended(
        self, community_id: CommunityId, unit_id: UnitId, now: datetime
    ) -> list[Relation]:
        """The unit's relations whose `valid_until` is open or after `now`."""
        ...

    def add(self, relation: Relation) -> None:
        """Raises `UnitFull` or `RelationConflict` when an exclusion constraint refuses it."""
        ...

    def save(self, relations: Sequence[Relation]) -> None:
        """Writes their slots, validity and renewal marks, checking the exclusions once after
        all of them (relations moved together may trade slots). Raises like `add`."""
        ...


class ChangeLog(Protocol):
    def add(self, entry: ChangeLogEntry) -> None: ...


class Rules(Protocol):
    def __call__(self, community_id: CommunityId) -> CommunityRules: ...
