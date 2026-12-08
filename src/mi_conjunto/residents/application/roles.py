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
    LastAdministrator,
    PersonRepository,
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
    RoleForbidden,
    RoleId,
    RoleRefused,
)
from mi_conjunto.shared.api import Clock


class Roles:
    def __init__(
        self,
        persons: PersonRepository,
        roles: RoleRepository,
        assignments: AssignmentRepository,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._persons = persons
        self._roles = roles
        self._assignments = assignments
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
        person = self._persons.get(community_id, person_id)
        role = self._roles.get(community_id, role_id)
        if person is None or role is None:
            raise RoleNotFound("No such person or role in this community")
        if not grantor.may_grant(role):
            raise RoleForbidden("That role holds a permission the granter does not hold")
        if person.id == grantor.person_id:
            raise RoleForbidden("Nobody assigns a role to themselves")
        assignment = RoleAssignment.grant(
            AssignmentId(self._new_id()), person, role, grantor.account_id, self._clock.now(), until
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
        role = self._roles.get(community_id, found.role_id)
        assert role is not None  # a composite foreign key holds it
        now = self._clock.now()
        if not grantor.may_grant(role):
            # Ending revokes access, so it needs what granting needs: every permission of the
            # role, and being an administrator to end `administrator` (author, 2026-12-08).
            raise RoleForbidden("Only someone who may grant a role may end it")
        if role.is_administrator:
            self._roles.lock(community_id, role.id)
            current = self._assignments.get(community_id, assignment_id)
            assert current is not None  # assignments are never deleted
            found = current
            if (
                found.active_at(now)
                and self._assignments.active_count(community_id, role.id, now) <= 1
            ):
                raise LastAdministrator("A community keeps at least one active administrator")
        ended = found.ended(now)
        if not self._assignments.end(ended, grantor.account_id, now):
            raise RoleRefused("The assignment has already ended")  # someone ended it first
        return ended
