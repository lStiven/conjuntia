"""What the use cases of residents need from the outside."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from mi_conjunto.communities.api import CommunityId, CommunityRules, UnitId
from mi_conjunto.residents.domain.change_log import ChangeLogEntry
from mi_conjunto.residents.domain.person import Person, PersonId
from mi_conjunto.residents.domain.relations import Relation
from mi_conjunto.residents.domain.roles import (
    AssignmentId,
    Grantor,
    Role,
    RoleAssignment,
    RoleChange,
    RoleId,
)
from mi_conjunto.shared.api import DomainError


class DuplicateDocument(DomainError):
    """A person with that document is already registered in the community: 409."""


class DuplicateRole(DomainError):
    """A role with that name (in any case) already exists in the community: 409."""


class AssignmentConflict(DomainError):
    """The person already holds that role over part of that time: 409."""


class RoleBusy(DomainError):
    """Another change to this role's assignments is in progress and did not finish in time:
    409, try again."""


class PersonBusy(DomainError):
    """Another change that counts what this person holds (a proxy of an assembly) is in
    progress and did not finish in time: 409, try again."""


class StaffBusy(DomainError):
    """Another staff registration of this community is in progress and did not finish in
    time: 409, try again."""


class RoleNotFound(DomainError):
    """No such role in this community, or another community's: 404."""


class AssignmentNotFound(DomainError):
    """No such assignment in this community, or another community's: 404."""


class LastAdministrator(DomainError):
    """Ending it would leave the community without an active administrator: 409."""


class AccountAlreadyLinked(DomainError):
    """That account already has a person in this community: 409."""


class PersonNotFound(DomainError):
    """No such person in this community, or another community's: 404."""


class NothingToComplete(DomainError):
    """The person has an account or no address to invite: 409."""


class NoAccountForAddress(DomainError):
    """The address has no account yet: invite it first (`POST /identity/invitations`), then
    register the person. Only a person with an account holds a role: 409."""


class UnitNotFound(DomainError):
    """The unit does not exist in this community (or is another community's): 404."""


@dataclass(frozen=True, slots=True)
class PersonSummary:
    """What a list of the community's persons shows: never a document or an address."""

    id: PersonId
    full_name: str
    is_minor: bool
    has_account: bool


@dataclass(frozen=True, slots=True)
class UnitAdult:
    """What the gate staff learn about an adult of a unit: a name to recognise and whether
    they answer for the unit (owner or tenant, without saying which)."""

    person_id: PersonId
    full_name: str
    is_titular: bool


class PersonRepository(Protocol):
    def add(self, person: Person) -> bool:
        """`False` if the document is already registered in the community."""
        ...

    def get(self, community_id: CommunityId, person_id: PersonId) -> Person | None: ...

    def link(self, person: Person) -> bool:
        """Stores the account of a person that had none and clears their address. `False` if
        the account already has a person in the community."""
        ...

    def names(
        self, community_id: CommunityId, person_ids: Collection[PersonId]
    ) -> dict[PersonId, str]:
        """Full names of those persons (not their documents), for lists a member may read."""
        ...

    def names_by_account(
        self, community_id: CommunityId, account_ids: Collection[UUID]
    ) -> dict[UUID, str]:
        """Full name of the person each account has here; an account with none is absent."""
        ...

    def summaries(
        self, community_id: CommunityId, person_ids: Collection[PersonId]
    ) -> dict[PersonId, PersonSummary]:
        """Name, minor flag and whether there is an account, for those persons."""
        ...

    def page(
        self,
        community_id: CommunityId,
        *,
        search: str | None,
        with_account: bool | None,
        limit: int,
        offset: int,
    ) -> tuple[list[PersonSummary], int]:
        """A page of adults by name and how many match in all (minors are never listed)."""
        ...

    def count_minors(self, community_id: CommunityId) -> int:
        """How many minors the community has registered."""
        ...

    def waiting_for(self, community_id: CommunityId, email: str) -> list[Person]:
        """The persons invited at that address who have no account yet and whom staff vouched
        for (`link_on_activation`): an activation links only those."""
        ...

    def vouch(self, community_id: CommunityId, person_id: PersonId) -> None:
        """Staff vouch for a waiting person's address, so its activation links them."""
        ...


class MembershipRepository(Protocol):
    def add(self, account_id: UUID, community_id: CommunityId, person_id: PersonId) -> None: ...


class AccountDirectory(Protocol):
    def lock(self, email: str) -> None:
        """Until the transaction ends, an activation of that address and a registration at it
        take turns, so whichever is second sees the first (see `Links`)."""
        ...

    def id_for_email(self, email: str) -> UUID | None:
        """The active account with that address, if any. Whoever may ask is the caller's
        decision: the answer says whether an address has an account anywhere."""
        ...


class Inviter(Protocol):
    def invite(self, email: str, full_name: str, community_id: CommunityId) -> None:
        """Sends the address an invitation to open an account (the caller holds the address
        lock)."""
        ...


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

    def lock_staff(self, community_id: CommunityId) -> None:
        """Serialize the community's staff registrations until the transaction ends, so two at
        once never pass the hourly cap. Raises `StaffBusy` when the wait runs out."""
        ...

    def staff_registered_since(self, community_id: CommunityId, since: datetime) -> list[datetime]:
        """The instants of the community's staff registrations after `since`."""
        ...


class Rules(Protocol):
    def __call__(self, community_id: CommunityId) -> CommunityRules: ...


class RoleRepository(Protocol):
    def add(self, role: Role) -> bool:
        """`False` if the community already has a role of that name, in any case."""
        ...

    def get(self, community_id: CommunityId, role_id: RoleId) -> Role | None: ...

    def all(self, community_id: CommunityId) -> list[Role]:
        """Every role of the community, by name."""
        ...

    def by_name(self, community_id: CommunityId, name: str) -> Role | None:
        """The role with that name, in any case."""
        ...

    def lock(self, community_id: CommunityId, role_id: RoleId) -> bool:
        """Until the transaction ends, so assignments of that role are changed one request at
        a time; `False` if the role is not in the community. Raises `RoleBusy` after waiting
        `LOCK_TIMEOUT_MS`."""
        ...

    def set_permissions(self, role: Role) -> bool:
        """Stores the permissions of a custom role; `False` for a system role or a role that is
        not in the community. The caller holds the role's lock and records the change."""
        ...


class GrantorSource(Protocol):
    """What the acting account holds right now, read inside the transaction."""

    def current(self, community_id: CommunityId, grantor: Grantor) -> Grantor:
        """The grantor with the permissions their roles give at this instant. The request's
        own copy was read before the role's lock was taken, so a use case that judges a role
        under its lock asks again: an edit that removed a permission from the grantor in the
        meantime must count. A platform grantor (no person) is returned unchanged."""
        ...


class RoleChangeRepository(Protocol):
    """The append-only history of the permissions of the community's roles."""

    def add(self, change: RoleChange) -> None: ...

    def for_role(self, community_id: CommunityId, role_id: RoleId) -> list[RoleChange]:
        """The role's edits, newest first."""
        ...


class AssignmentRepository(Protocol):
    def add(self, assignment: RoleAssignment) -> None:
        """Raises `AssignmentConflict` when the person holds that role over part of that time;
        the transaction is then aborted, as with the relations."""
        ...

    def get(
        self, community_id: CommunityId, assignment_id: AssignmentId
    ) -> RoleAssignment | None: ...

    def end(self, assignment: RoleAssignment, by: UUID, now: datetime) -> bool:
        """Writes the new `valid_until` and who ended it, only if the assignment is still open
        at `now`: `False` when someone ended it first, so the first record stands."""
        ...

    def in_force(self, community_id: CommunityId, now: datetime) -> list[RoleAssignment]:
        """The community's assignments in force at `now`, oldest first."""
        ...

    def active_count(self, community_id: CommunityId, role_id: RoleId, now: datetime) -> int:
        """The assignments of the role in force at `now`."""
        ...


@dataclass(frozen=True, slots=True)
class EndedRelation:
    """A tenancy, or a household member that followed one, that has ended and was not
    announced yet."""

    unit_id: UnitId
    person_id: PersonId
    ended_at: datetime
    follows_tenancy: bool


@dataclass(frozen=True, slots=True)
class DueNotice:
    unit_id: UnitId
    tenant_id: PersonId
    ends_at: datetime
    owner_ids: tuple[PersonId, ...]
    not_renewing: bool


class Expiry(Protocol):
    """What the expiry job reads and marks, inside one community's context."""

    def claim_ended(
        self, community_id: CommunityId, now: datetime, limit: int
    ) -> list[EndedRelation]:
        """Marks up to `limit` ended tenancies and household as announced and returns them.
        `FOR UPDATE SKIP LOCKED`: two runs never claim the same row."""
        ...

    def claim_due_notices(
        self, community_id: CommunityId, now: datetime, notice: timedelta, limit: int
    ) -> list[DueNotice]:
        """Marks up to `limit` tenancies ending within `notice` as noticed for their current
        end and returns them with the unit's owners. Same locking."""
        ...
