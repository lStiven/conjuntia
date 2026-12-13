"""Roles and their assignments (M8.2).

A role is a name with permissions from the catalogue. It is assigned to a person with an
account, permanently or until an instant. Two system roles exist in every community:
`administrator` (every permission, immutable) and `guard`. Whether a role is held is decided
at the instant of the request, so an expiry or an end needs no event.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Final, NewType
from uuid import UUID

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.person import Person, PersonId
from mi_conjunto.shared.api import DomainError

RoleId = NewType("RoleId", UUID)
AssignmentId = NewType("AssignmentId", UUID)

ROLE_NAME_MAX_LENGTH: Final = 60
ADMINISTRATOR: Final = "administrator"
GUARD: Final = "guard"
SYSTEM_ROLES: Final = {
    ADMINISTRATOR: frozenset(Permission),
    GUARD: frozenset({Permission.GATEHOUSE_OPERATE}),
}


class RoleRefused(DomainError):
    """A role or an assignment breaks one of its rules: 422 (409 when it clashes)."""


class RoleForbidden(DomainError):
    """The person granting or ending is not allowed to: 403."""


@dataclass(frozen=True, slots=True)
class Grantor:
    """Who creates a role, or assigns or ends one: their account, their person (`None` for a
    platform administrator) and what they hold. `administrator` is the system role."""

    account_id: UUID
    person_id: PersonId | None
    permissions: frozenset[Permission]
    administrator: bool
    platform: bool = False  # acting as the platform: recorded in what the grantor writes

    def may_grant(self, role: Role) -> bool:
        """Nobody grants a permission they do not hold, and only an administrator grants or
        ends `administrator` (author, 2026-12-07)."""
        if role.is_administrator and not self.administrator:
            return False
        return role.permissions <= self.permissions

    def may_edit(self, role: Role, new_permissions: frozenset[Permission]) -> bool:
        """Editing changes what everyone holding the role may do, so it needs every permission
        the role has now and every one it would have (technical decision, 2026-12-12)."""
        return role.permissions <= self.permissions and new_permissions <= self.permissions


@dataclass(frozen=True, slots=True)
class Role:
    id: RoleId
    community_id: CommunityId
    name: str
    permissions: frozenset[Permission]
    system: bool = False

    def __post_init__(self) -> None:
        name = self.name
        if not name or name != " ".join(name.split()) or len(name) > ROLE_NAME_MAX_LENGTH:
            raise RoleRefused(
                f"A role name is required, without extra whitespace, at most "
                f"{ROLE_NAME_MAX_LENGTH} characters"
            )
        if not self.permissions:
            raise RoleRefused("A role has at least one permission")
        if self.system and SYSTEM_ROLES.get(name) != self.permissions:
            raise RoleRefused("A system role keeps its name and its permissions")

    @property
    def is_administrator(self) -> bool:
        return self.system and self.name == ADMINISTRATOR

    @classmethod
    def custom(
        cls,
        id: RoleId,
        community_id: CommunityId,
        name: str,
        permissions: Iterable[Permission],
    ) -> Role:
        """A role the community's administrators define; it never reuses a system name."""
        folded = " ".join(name.split())
        if folded.casefold() in SYSTEM_ROLES or folded.lower() in SYSTEM_ROLES:
            raise RoleRefused(f"'{name}' is a system role")
        return cls(id, community_id, name, frozenset(permissions))

    @classmethod
    def system_role(cls, id: RoleId, community_id: CommunityId, name: str) -> Role:
        return cls(id, community_id, name, SYSTEM_ROLES[name], system=True)

    def with_permissions(self, permissions: Iterable[Permission]) -> Role:
        """The same role with other permissions. A system role is never edited."""
        if self.system:
            raise RoleRefused("A system role keeps its permissions")
        return replace(self, permissions=frozenset(permissions))


@dataclass(frozen=True, slots=True)
class RoleChange:
    """One edit of a role's permissions, kept forever: who, when, before and after."""

    id: UUID
    community_id: CommunityId
    role_id: RoleId
    previous: frozenset[Permission]
    new: frozenset[Permission]
    changed_by: UUID  # the account
    changed_at: datetime
    by_platform: bool = False  # the platform acted, whatever person the account has here


@dataclass(frozen=True, slots=True)
class RoleAssignment:
    """`[valid_from, valid_until)`, `valid_until` open for a permanent one."""

    id: AssignmentId
    community_id: CommunityId
    person_id: PersonId
    role_id: RoleId
    granted_by: UUID  # the account that granted it
    valid_from: datetime
    valid_until: datetime | None
    by_platform: bool = False  # the platform granted it, whatever person the account has here

    def __post_init__(self) -> None:
        for instant in (self.valid_from, self.valid_until):
            if instant is not None and instant.utcoffset() != timedelta(0):
                raise RoleRefused("Instants must be in UTC")
        if self.valid_until is not None and self.valid_until < self.valid_from:
            raise RoleRefused("An assignment cannot end before it starts")

    @classmethod
    def grant(
        cls,
        id: AssignmentId,
        person: Person,
        role: Role,
        granted_by: UUID,
        now: datetime,
        until: datetime | None,
        *,
        by_platform: bool = False,
    ) -> RoleAssignment:
        """Only a person with an account holds a role, and only in their own community."""
        if person.account_id is None:
            raise RoleRefused("Only a person with an account holds a role")
        if person.community_id != role.community_id:
            raise RoleRefused("The role belongs to another community")
        if until is not None and until <= now:
            raise RoleRefused("An assignment ends after it starts")
        if until is not None and role.is_administrator:
            raise RoleRefused("The administrator role is always permanent")
        return cls(id, person.community_id, person.id, role.id, granted_by, now, until, by_platform)

    def active_at(self, at: datetime) -> bool:
        return self.valid_from <= at and (self.valid_until is None or at < self.valid_until)

    def ended(self, now: datetime) -> RoleAssignment:
        """Ends it now; one that has not started is cancelled (an empty range, never deleted)."""
        if self.valid_until is not None and self.valid_until <= now:
            raise RoleRefused("The assignment has already ended")
        return replace(self, valid_until=max(now, self.valid_from))


def permissions_at(
    roles: Iterable[Role], assignments: Iterable[RoleAssignment], at: datetime
) -> frozenset[Permission]:
    """What the assignments in force at `at` grant: the union of their roles' permissions."""
    by_id = {role.id: role for role in roles}
    held: set[Permission] = set()
    for assignment in assignments:
        role = by_id.get(assignment.role_id)
        if role is not None and assignment.active_at(at):
            held |= role.permissions
    return frozenset(held)
