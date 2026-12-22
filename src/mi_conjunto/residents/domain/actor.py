"""Who is acting in a community, as the request pipeline resolved them (M8.2c).

An `Actor` is immutable and built once per request, from what is valid at the request's
instant: nothing is cached, so a revoked permission or an ended tenancy stops counting at once.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.residents.domain.capabilities import Capability, capabilities
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.person import PersonId
from mi_conjunto.residents.domain.relations import RelationKind
from mi_conjunto.residents.domain.roles import Grantor


@dataclass(frozen=True, slots=True)
class UnitRelation:
    """One relation in force. `leased`: the unit has a tenancy in force."""

    unit_id: UnitId
    kind: RelationKind
    leased: bool


@dataclass(frozen=True, slots=True)
class Standing:
    """What a person holds in their community at one instant."""

    person_id: PersonId
    permissions: frozenset[Permission]
    relations: tuple[UnitRelation, ...]
    administrator: bool = False  # holds the system role `administrator`

    @property
    def is_member(self) -> bool:
        """A person with no valid role and no valid relation is no longer a member (an
        expired tenant): the pipeline answers 404, not 403."""
        return bool(self.permissions) or bool(self.relations)


@dataclass(frozen=True, slots=True)
class Actor:
    account_id: UUID
    community_id: CommunityId
    person_id: PersonId | None  # None for a platform administrator
    permissions: frozenset[Permission]
    relations: tuple[UnitRelation, ...]
    is_platform: bool
    administrator: bool = False
    # A platform administrator in a community that already has an administrator: they read
    # with every staff permission and change nothing (author, 2026-12-15).
    read_only: bool = False

    @classmethod
    def platform(
        cls, account_id: UUID, community_id: CommunityId, *, read_only: bool = False
    ) -> Actor:
        """A platform administrator holds every staff permission and no relation (recorded
        in every audit row). Onboarding loads a community's units before it has an
        administrator; once it has one, the platform only reads (`read_only`)."""
        return cls(account_id, community_id, None, frozenset(Permission), (), True, True, read_only)

    @classmethod
    def member(cls, account_id: UUID, community_id: CommunityId, standing: Standing) -> Actor:
        return cls(
            account_id,
            community_id,
            standing.person_id,
            standing.permissions,
            standing.relations,
            False,
            standing.administrator,
        )

    def grantor(self) -> Grantor:
        """The actor as someone who creates roles and assigns or ends them."""
        return Grantor(
            self.account_id,
            self.person_id,
            self.permissions,
            self.administrator,
            self.is_platform,
        )

    def has(self, permission: Permission) -> bool:
        return permission in self.permissions

    def owns(self, unit_id: UnitId) -> bool:
        """An owner relation in force with that unit."""
        return any(r.kind is RelationKind.OWNER and r.unit_id == unit_id for r in self.relations)

    def is_titular(self, unit_id: UnitId) -> bool:
        """An owner or tenant relation in force with that unit (not household)."""
        return any(
            r.kind in (RelationKind.OWNER, RelationKind.TENANT) and r.unit_id == unit_id
            for r in self.relations
        )

    def related_to(self, unit_id: UnitId) -> bool:
        """Any relation in force with that unit."""
        return any(r.unit_id == unit_id for r in self.relations)

    def can(
        self, capability: Capability, unit_id: UnitId, *, tenant_may_enter_lottery: bool = False
    ) -> bool:
        """Whether a relation in force with that unit grants the capability. A platform
        administrator has no relation, so no unit capability: they act through permissions."""
        return any(
            capability
            in capabilities(
                relation.kind,
                leased=relation.leased,
                tenant_may_enter_lottery=tenant_may_enter_lottery,
            )
            for relation in self.relations
            if relation.unit_id == unit_id
        )
