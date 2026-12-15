"""Use cases on roles and their assignments (M8.2).

Who may call each one is decided by the route's permission (`community.configure`). Nothing
commits here: the route does, once, before answering.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime
from uuid import UUID, uuid4

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.application.ports import (
    AssignmentNotFound,
    AssignmentRepository,
    DuplicateRole,
    GrantorSource,
    LastAdministrator,
    PersonRepository,
    RoleChangeRepository,
    RoleNotFound,
    RoleRepository,
)
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.person import PersonId
from mi_conjunto.residents.domain.roles import (
    SYSTEM_ROLES,
    AssignmentId,
    Grantor,
    Role,
    RoleAssignment,
    RoleChange,
    RoleForbidden,
    RoleId,
    RoleRefused,
)
from mi_conjunto.shared.api import Clock


def _still_configures(grantor: Grantor) -> None:
    """The route checked `community.configure` on a copy read before the lock; the authority
    read again under it must still include it, whatever the target role holds."""
    if Permission.COMMUNITY_CONFIGURE not in grantor.permissions:
        raise RoleForbidden("Roles and assignments need community.configure")


class RoleEditing:
    """Edits the permissions of a custom role and keeps every edit (technical decision,
    2026-12-12). Nothing commits here: the route does."""

    def __init__(
        self,
        roles: RoleRepository,
        changes: RoleChangeRepository,
        grantors: GrantorSource,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._roles = roles
        self._changes = changes
        self._grantors = grantors
        self._clock = clock
        self._new_id = new_id

    def edit(
        self,
        community_id: CommunityId,
        grantor: Grantor,
        role_id: RoleId,
        permissions: Iterable[Permission],
    ) -> Role:
        """Takes the role's lock first, so two edits at once record each other's result as
        their "before". The same permissions change nothing and write nothing."""
        if not self._roles.lock(community_id, role_id):
            raise RoleNotFound("No such role in this community")
        role = self._roles.get(community_id, role_id)
        assert role is not None  # locked a moment ago, and roles are never deleted
        edited = role.with_permissions(permissions)  # refuses a system role or an empty set
        # The authority is read again under the lock: the request's copy may predate an edit
        # of another role the grantor holds that took a permission away.
        grantor = self._grantors.current(community_id, grantor)
        _still_configures(grantor)
        if not grantor.may_edit(role, edited.permissions):
            raise RoleForbidden("Editing a role needs every permission it has and will have")
        if edited.permissions == role.permissions:
            return role
        if not self._roles.set_permissions(edited):
            raise RoleRefused("A system role keeps its permissions")
        self._changes.add(
            RoleChange(
                id=self._new_id(),
                community_id=community_id,
                role_id=role_id,
                previous=role.permissions,
                new=edited.permissions,
                changed_by=grantor.account_id,
                changed_at=self._clock.now(),
                by_platform=grantor.platform,
            )
        )
        return edited

    def history(self, community_id: CommunityId, role_id: RoleId) -> list[RoleChange]:
        if self._roles.get(community_id, role_id) is None:
            raise RoleNotFound("No such role in this community")
        return self._changes.for_role(community_id, role_id)


class Roles:
    def __init__(
        self,
        persons: PersonRepository,
        roles: RoleRepository,
        assignments: AssignmentRepository,
        grantors: GrantorSource,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._persons = persons
        self._roles = roles
        self._assignments = assignments
        self._grantors = grantors
        self._clock = clock
        self._new_id = new_id

    def seed_system_roles(self, community_id: CommunityId) -> dict[str, Role]:
        """The community's system roles, created on first use. Idempotent, also when two
        requests seed at once: the unique name decides and both read the same rows."""
        seeded: dict[str, Role] = {}
        for name in SYSTEM_ROLES:
            role = Role.system_role(RoleId(self._new_id()), community_id, name)
            self._roles.add(role)
            stored = self._roles.by_name(community_id, name)
            assert stored is not None  # this transaction sees its own insert or the winner's
            if not stored.system:  # fail closed: a custom role never stands for a system one
                raise RoleRefused(f"'{name}' is taken by a role that is not the system role")
            seeded[name] = stored
        return seeded

    def create_role(
        self,
        community_id: CommunityId,
        grantor: Grantor,
        name: str,
        permissions: Iterable[Permission],
    ) -> Role:
        role = Role.custom(RoleId(self._new_id()), community_id, name, permissions)
        if not grantor.may_grant(role):
            raise RoleForbidden("A role cannot hold a permission its creator does not hold")
        if not self._roles.add(role):
            raise DuplicateRole(f"The community already has a role named '{name}'")
        return role

    def assign(
        self,
        community_id: CommunityId,
        grantor: Grantor,
        person_id: PersonId,
        role_id: RoleId,
        until: datetime | None,
    ) -> RoleAssignment:
        # The role's lock first, like an edit: an assignment judged against a role that is
        # edited a moment later would give its holder permissions the granter lacks.
        locked = self._roles.lock(community_id, role_id)
        person = self._persons.get(community_id, person_id)
        role = self._roles.get(community_id, role_id) if locked else None
        if person is None or role is None:
            raise RoleNotFound("No such person or role in this community")
        grantor = self._grantors.current(community_id, grantor)
        _still_configures(grantor)
        if not grantor.may_grant(role):
            raise RoleForbidden("That role holds a permission the granter does not hold")
        # By person, and by account: a platform grantor has no person, and its account may be
        # this person's (security review, 2026-12-15).
        if person.id == grantor.person_id or person.account_id == grantor.account_id:
            raise RoleForbidden("Nobody assigns a role to themselves")
        assignment = RoleAssignment.grant(
            AssignmentId(self._new_id()),
            person,
            role,
            grantor.account_id,
            self._clock.now(),
            until,
            by_platform=grantor.platform,
        )
        self._assignments.add(assignment)
        return assignment

    def end(
        self, community_id: CommunityId, grantor: Grantor, assignment_id: AssignmentId
    ) -> RoleAssignment:
        """Ends an assignment now. The last administrator is never ended: the role row is
        locked first, so two administrators ending each other at once leave one."""
        found = self._assignments.get(community_id, assignment_id)
        if found is None:
            raise AssignmentNotFound("No such assignment in this community")
        # The role's lock first, as `assign` and an edit do (one order, so none of them
        # deadlocks), and only then the role and the grantor's authority.
        if not self._roles.lock(community_id, found.role_id):
            raise AssignmentNotFound("No such assignment in this community")
        grantor = self._grantors.current(community_id, grantor)
        _still_configures(grantor)
        role = self._roles.get(community_id, found.role_id)
        assert role is not None  # locked a moment ago
        now = self._clock.now()
        if not grantor.may_grant(role):
            # Ending revokes access, so it needs what granting needs: every permission of the
            # role, and being an administrator to end `administrator` (author, 2026-12-08).
            raise RoleForbidden("Only someone who may grant a role may end it")
        current = self._assignments.get(community_id, assignment_id)
        assert current is not None  # assignments are never deleted
        found = current
        if (
            role.is_administrator
            and found.active_at(now)
            and self._assignments.active_count(community_id, role.id, now) <= 1
        ):
            raise LastAdministrator("A community keeps at least one active administrator")
        ended = found.ended(now)
        if not self._assignments.end(ended, grantor.account_id, now):
            raise RoleRefused("The assignment has already ended")  # someone ended it first
        return ended
