"""What changed in the people of a community, and `OwnerRemoved`.

The change log is append-only: who, when, what and the ids and instants involved, never a
name or a document.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import NewType
from uuid import UUID

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.residents.domain.person import PersonId
from mi_conjunto.residents.domain.relations import Change, Relation, RelationId, RelationKind
from mi_conjunto.shared.api import DomainError

ChangeLogId = NewType("ChangeLogId", UUID)


class Action(StrEnum):
    PERSON_REGISTERED = "person_registered"
    RELATION_STARTED = "relation_started"
    RELATION_CLOSED = "relation_closed"
    RELATION_CANCELLED = "relation_cancelled"
    LEASE_END_CHANGED = "lease_end_changed"
    LEASE_NOT_RENEWING = "lease_not_renewing"
    LEASE_DATES_CHANGED = "lease_dates_changed"
    # A person registered as staff, with no unit (2026-12-09): also what the hourly cap counts.
    STAFF_REGISTERED = "staff_registered"


@dataclass(frozen=True, slots=True)
class ChangeLogEntry:
    """`by` is the acting account. Relation entries carry the unit, relation, kind and the
    validity before and after."""

    id: ChangeLogId
    community_id: CommunityId
    at: datetime
    by: UUID
    action: Action
    person_id: PersonId
    unit_id: UnitId | None = None
    relation_id: RelationId | None = None
    kind: RelationKind | None = None
    previous_from: datetime | None = None
    new_from: datetime | None = None
    previous_until: datetime | None = None
    new_until: datetime | None = None

    def __post_init__(self) -> None:
        if self.at.utcoffset() != timedelta(0):
            raise DomainError("A change is recorded in UTC")
        about_relation = self.action not in (Action.PERSON_REGISTERED, Action.STAFF_REGISTERED)
        if about_relation != (self.relation_id is not None):
            raise DomainError("Only a relation change names a relation")


def started(entry_id: UUID, relation: Relation, at: datetime, by: UUID) -> ChangeLogEntry:
    return ChangeLogEntry(
        id=ChangeLogId(entry_id),
        community_id=relation.community_id,
        at=at,
        by=by,
        action=Action.RELATION_STARTED,
        person_id=relation.person_id,
        unit_id=relation.unit_id,
        relation_id=relation.id,
        kind=relation.kind,
        new_from=relation.valid_from,
        new_until=relation.valid_until,
    )


def changed(
    entry_id: UUID, change: Change, action: Action, at: datetime, by: UUID
) -> ChangeLogEntry:
    relation = change.relation
    if action is Action.RELATION_CLOSED and relation.cancelled:
        action = Action.RELATION_CANCELLED
    return ChangeLogEntry(
        id=ChangeLogId(entry_id),
        community_id=relation.community_id,
        at=at,
        by=by,
        action=action,
        person_id=relation.person_id,
        unit_id=relation.unit_id,
        relation_id=relation.id,
        kind=relation.kind,
        previous_from=change.before.valid_from,
        new_from=relation.valid_from,
        previous_until=change.before.valid_until,
        new_until=relation.valid_until,
    )


@dataclass(frozen=True, slots=True)
class OwnerRemoved:
    """Published in the transaction that closes an owner's relation. `assemblies` and
    `gatehouse` void that owner's proxies, passes and QR codes when they react (later
    milestones); the unit's reservations stay."""

    community_id: CommunityId
    unit_id: UnitId
    person_id: PersonId
    at: datetime


@dataclass(frozen=True, slots=True)
class TenancyEnded:
    """Published by the expiry job once a tenancy, or a household member that followed one,
    has ended (by its date or because it was closed). `gatehouse` and `reservations` void that
    person's passes and future reservations in the unit when they react. Correctness never waits
    for it: their request-time check, `residents.api.has_unit_access`, already refuses the
    person."""

    community_id: CommunityId
    unit_id: UnitId
    person_id: PersonId
    at: datetime


@dataclass(frozen=True, slots=True)
class LeaseNotRenewing:
    """Published in the transaction where an owner marks a tenancy "not renewing": the tenant
    is told at once, whether or not the 90-day notice went out already (author, 2026-12-08)."""

    community_id: CommunityId
    unit_id: UnitId
    tenant_id: PersonId
    ends_at: datetime


@dataclass(frozen=True, slots=True)
class LeaseEnding:
    """Published by the expiry job once, 90 days before a tenancy ends (at once if it is
    registered with less left), and again if the lease is extended and the new end comes within
    those 90 days: the owners are asked to confirm the renewal and the tenant is told when the
    lease ends (approved 2026-12-04, tenant included by the author 2026-12-08). `notifications`
    reacts. Nothing renews by itself."""

    community_id: CommunityId
    unit_id: UnitId
    tenant_id: PersonId
    owner_ids: tuple[PersonId, ...]
    ends_at: datetime
    not_renewing: bool
