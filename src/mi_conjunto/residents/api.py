"""Public interface of residents: the only thing other modules may import.

- `PersonId`: a person of one community.
- `Permission`: the catalogue of staff permissions (roles carry these and nothing else).
- `Capability`: what a relation with a unit lets a person do (a fixed matrix, not roles).
- `Actor`: who acts in a community, resolved per request and immutable: `has(permission)`,
  `can(capability, unit_id)`.
- `CommunityAccess(*permissions)`: the route dependency of every `/communities/{community_id}/...`
  route (`actor: Annotated[Actor, CommunityAccess(Permission.UNITS_MANAGE)]`; no argument: any
  member). `COMMUNITY_ACCESS_RESPONSES` is what it answers, for `responses=`.
- `guard_for(permission)`: the real check behind `shared.api.community_guard` for modules below
  `residents` (wired in `main.py`).
- `OwnerRemoved`: published in the transaction that closes an owner's relation with a unit;
  subscribe in `main.subscribe_reactions` to void what that owner created there.

- `is_owner`, `has_unit_access`, `has_permission`: what other modules ask at request time, at
  the instant given, read from PostgreSQL every time (no cache, so a revocation or an expiry
  is effective at once). The session must already be inside the community.
- `unit_has_owner`: whether a unit has an owner in force (a manual attendance asks).
- `is_resident`: whether a person holds any relation with any unit (a proxy holder must be one).
- `lock_person`, `PersonBusy`: locks a person's row so a count of what they hold (the proxies of
  an assembly) and its write cannot interleave with another's.
- `is_titular`: an owner or tenant relation in force (not household), for what only they may do.
- `titulars_of_unit`: the persons who are owners or tenants of a unit at an instant.
- `relation_started`: when a person's relation with a unit began, so a reader sees only the
  history since then; `adults_of_unit`: a unit's adults (`UnitAdult`: id, name and whether they
  are an owner or tenant, without saying which), for the gate staff.
- `account_of`: the account a person is linked to (notifications resolves addresses with it).
- `names_by_account`: the full name of the person each account has here, for an audit's "who".
- `names_of_persons`: the full name of each person asked for, for whoever may know who they are.
- `TenancyEnded`, `LeaseEnding`, `ANNOUNCE_EXPIRY`, `AnnounceExpiryHandler`: the events of the
  recurring expiry job and the job itself, for the composition root.
- `LeaseNotRenewing`: published when an owner marks a lease "not renewing".
- `audience`: the owners of the community at an instant, in unit order (tower, then unit
  number), each person once: who a notice of meeting goes to.
"""

import re
from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from mi_conjunto.communities.api import CommunityId, UnitId, unit_labels
from mi_conjunto.residents.adapters.access import (
    COMMUNITY_ACCESS_RESPONSES,
    CommunityAccess,
    guard_for,
)
from mi_conjunto.residents.adapters.jobs import ANNOUNCE_EXPIRY, AnnounceExpiryHandler
from mi_conjunto.residents.adapters.postgres_repositories import (
    PostgresAccess,
    PostgresPersonRepository,
    PostgresStandings,
)
from mi_conjunto.residents.application.ports import PersonBusy, UnitAdult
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


def unit_has_owner(
    session: Session, community_id: CommunityId, unit_id: UnitId, at: datetime
) -> bool:
    """Whether the unit has an owner in force at `at`: a unit with none is managed by the
    administrator and nobody can stand for it (an assembly's attendance asks)."""
    return PostgresAccess(session).unit_has_owner(community_id, unit_id, at)


def is_resident(
    session: Session, community_id: CommunityId, person_id: PersonId, at: datetime
) -> bool:
    """Whether the person holds any relation with any unit at `at` (owner, tenant or
    household): who can enter the community's app as a resident."""
    return PostgresAccess(session).is_resident(community_id, person_id, at)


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


def _natural(text: str) -> list[tuple[int, int, str]]:
    """Orders "2" before "10" and "A" after both: numbers by value, the rest as text."""
    return [
        (0, int(part), "") if part.isdecimal() else (1, 0, part.casefold())
        for part in re.split(r"(\d+)", text)
        if part
    ]


def audience(session: Session, community_id: CommunityId, at: datetime) -> list[PersonId]:
    """The owners of the community at `at`, ordered by tower and unit number (natural order),
    each person once, at their first unit. Owners only: a tenant does not vote and the notice of
    meeting is the owners' (Ley 675), proposed default pending the author. Scopes narrower than
    the whole community (a tower, given units) come with their first caller."""
    held = PostgresAccess(session).owners(community_id, at)
    labels = unit_labels(session, community_id, {unit for unit, _ in held})
    ordered = sorted(
        ((unit, person) for unit, person in held if unit in labels),
        key=lambda pair: (_natural(labels[pair[0]][0]), _natural(labels[pair[0]][1]), str(pair[1])),
    )
    return list(dict.fromkeys(person for _, person in ordered))


def relation_started(
    session: Session, community_id: CommunityId, person_id: PersonId, unit_id: UnitId, at: datetime
) -> datetime | None:
    """When the person's earliest relation in force with the unit began (`None` if they have
    none at `at`): where what they may read of the unit's history starts."""
    return PostgresAccess(session).relation_started(community_id, person_id, unit_id, at)


def adults_of_unit(
    session: Session, community_id: CommunityId, unit_id: UnitId, at: datetime
) -> list[UnitAdult]:
    """The adults related to the unit at `at`, by name: no minors, no document, no address, and
    only whether they are an owner or tenant, never which. For the gate staff, who must name a
    resident and know who may authorise an entry."""
    return PostgresAccess(session).adults_of_unit(community_id, unit_id, at)


def account_of(session: Session, community_id: CommunityId, person_id: PersonId) -> UUID | None:
    """The identity account a person is linked to; `None` for a minor or someone not linked
    yet. For the module that sends to persons, which then asks identity for the address."""
    return PostgresAccess(session).account_of(community_id, person_id)


def names_by_account(
    session: Session, community_id: CommunityId, account_ids: Collection[UUID]
) -> dict[UUID, str]:
    """Full name of the person each account has in the community, so a module that records
    accounts can say who acted. An account with no person here is absent. The caller checks
    that the reader may know it, and never names whoever acted as the platform."""
    return PostgresPersonRepository(session).names_by_account(community_id, account_ids)


def names_of_persons(
    session: Session, community_id: CommunityId, person_ids: Collection[PersonId]
) -> dict[PersonId, str]:
    """Full name of each person of the community, names only; an unknown id is absent. The
    caller checks that the reader may know them."""
    return PostgresPersonRepository(session).names(community_id, person_ids)


def lock_person(session: Session, community_id: CommunityId, person_id: PersonId) -> bool:
    """Locks the person's row until the transaction ends, so whoever counts what the person
    holds (the proxies of an assembly) counts and writes before another does the same. `False`
    when the person is not in this community; `PersonBusy` after 5 seconds of waiting."""
    return PostgresPersonRepository(session).lock(community_id, person_id)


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
    "PersonBusy",
    "PersonId",
    "TenancyEnded",
    "UnitAdult",
    "account_of",
    "adults_of_unit",
    "audience",
    "guard_for",
    "has_permission",
    "has_unit_access",
    "is_owner",
    "is_resident",
    "is_titular",
    "lock_person",
    "names_by_account",
    "names_of_persons",
    "relation_started",
    "titulars_of_unit",
    "unit_has_owner",
]
