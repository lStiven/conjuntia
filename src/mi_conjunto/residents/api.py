"""Public interface of residents: the only thing other modules may import.

- `PersonId`: a person of one community.
- `Permission`: the catalogue of staff permissions (roles carry these and nothing else).
- `Capability`: what a relation with a unit lets a person do (a fixed matrix, not roles).
- `Actor`: who acts in a community, resolved per request and immutable: `has(permission)`,
  `can(capability, unit_id)`.
- `CommunityAccess(permission)`: the route dependency of every `/communities/{community_id}/...`
  route (`actor: Annotated[Actor, CommunityAccess(Permission.UNITS_MANAGE)]`; no argument: any
  member). `COMMUNITY_ACCESS_RESPONSES` is what it answers, for `responses=`.
- `guard_for(permission)`: the real check behind `shared.api.community_guard` for modules below
  `residents` (wired in `main.py`).
- `OwnerRemoved`: published in the transaction that closes an owner's relation with a unit;
  subscribe in `main.subscribe_reactions` to void what that owner created there.

- `is_owner`, `has_unit_access`, `has_permission`: what other modules ask at request time, at
  the instant given, read from PostgreSQL every time (no cache, so a revocation or an expiry
  is effective at once). The session must already be inside the community.
- `is_titular`: an owner or tenant relation in force (not household), for what only they may do.
- `titulars_of_unit`: the persons who are owners or tenants of a unit at an instant.
- `relation_started`: when a person's relation with a unit began, so a reader sees only the
  history since then; `adults_of_unit`: the id and name of a unit's adults, for the gate staff.
- `account_of`: the account a person is linked to (notifications resolves addresses with it).
- `TenancyEnded`, `LeaseEnding`, `ANNOUNCE_EXPIRY`, `AnnounceExpiryHandler`: the events of the
  recurring expiry job and the job itself, for the composition root.
- `LeaseNotRenewing`: published when an owner marks a lease "not renewing".
- `audience` arrives with M11, its first caller.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.residents.adapters.access import (
    COMMUNITY_ACCESS_RESPONSES,
    CommunityAccess,
    guard_for,
)
from mi_conjunto.residents.adapters.jobs import ANNOUNCE_EXPIRY, AnnounceExpiryHandler
from mi_conjunto.residents.adapters.postgres_repositories import PostgresAccess, PostgresStandings
from mi_conjunto.residents.domain.actor import Actor
from mi_conjunto.residents.domain.capabilities import Capability
from mi_conjunto.residents.domain.change_log import (
    LeaseEnding,
    LeaseNotRenewing,
    OwnerRemoved,
    TenancyEnded,
)
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.person import PersonId
from mi_conjunto.residents.domain.relations import RelationKind


def is_owner(
    session: Session, community_id: CommunityId, person_id: PersonId, unit_id: UnitId, at: datetime
) -> bool:
    """Whether the person is an owner of the unit at `at`."""
    return PostgresAccess(session).has_relation(
        community_id, person_id, unit_id, at, RelationKind.OWNER
    )


def has_unit_access(
    session: Session, community_id: CommunityId, person_id: PersonId, unit_id: UnitId, at: datetime
) -> bool:
    """Whether the person holds any relation with the unit at `at` (owner, tenant or
    household). A tenant whose lease ended, and their household, are refused here the instant
    it ends, whether or not the expiry job has run."""
    return PostgresAccess(session).has_relation(community_id, person_id, unit_id, at, None)


def is_titular(
    session: Session, community_id: CommunityId, person_id: PersonId, unit_id: UnitId, at: datetime
) -> bool:
    """Whether the person is an owner or a tenant of the unit at `at` (a household member is
    not); read every time, so an ended lease refuses at once."""
    return PostgresAccess(session).is_titular(community_id, person_id, unit_id, at)


def titulars_of_unit(
    session: Session, community_id: CommunityId, unit_id: UnitId, at: datetime
) -> list[PersonId]:
    """The owners and tenants of the unit at `at` (household members are not), for whoever
    must tell the people responsible for it, such as a package at the gate."""
    return PostgresAccess(session).titulars(community_id, unit_id, at)


def relation_started(
    session: Session, community_id: CommunityId, person_id: PersonId, unit_id: UnitId, at: datetime
) -> datetime | None:
    """When the person's earliest relation in force with the unit began (`None` if they have
    none at `at`): where what they may read of the unit's history starts."""
    return PostgresAccess(session).relation_started(community_id, person_id, unit_id, at)


def adults_of_unit(
    session: Session, community_id: CommunityId, unit_id: UnitId, at: datetime
) -> list[tuple[PersonId, str]]:
    """Id and full name of the adults related to the unit at `at`, by name: no minors, no
    document, no address, no kind of relation. For the gate staff, who must name a resident."""
    return PostgresAccess(session).adults_of_unit(community_id, unit_id, at)


def account_of(session: Session, community_id: CommunityId, person_id: PersonId) -> UUID | None:
    """The identity account a person is linked to; `None` for a minor or someone not linked
    yet. For the module that sends to persons, which then asks identity for the address."""
    return PostgresAccess(session).account_of(community_id, person_id)


def has_permission(
    session: Session,
    community_id: CommunityId,
    person_id: PersonId,
    permission: Permission,
    at: datetime,
) -> bool:
    """Whether a role in force at `at` gives the person the permission."""
    return permission in PostgresStandings(session).load(community_id, person_id, at).permissions


__all__ = [
    "ANNOUNCE_EXPIRY",
    "COMMUNITY_ACCESS_RESPONSES",
    "Actor",
    "AnnounceExpiryHandler",
    "Capability",
    "CommunityAccess",
    "LeaseEnding",
    "LeaseNotRenewing",
    "OwnerRemoved",
    "Permission",
    "PersonId",
    "TenancyEnded",
    "account_of",
    "adults_of_unit",
    "guard_for",
    "has_permission",
    "has_unit_access",
    "is_owner",
    "is_titular",
    "relation_started",
    "titulars_of_unit",
]
