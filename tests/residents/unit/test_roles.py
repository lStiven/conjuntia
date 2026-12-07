"""Roles, assignments and the permissions held at an instant (M8.2)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.person import Document, DocumentType, Person, PersonId
from mi_conjunto.residents.domain.roles import (
    ADMINISTRATOR,
    GUARD,
    ROLE_NAME_MAX_LENGTH,
    AssignmentId,
    Role,
    RoleAssignment,
    RoleId,
    RoleRefused,
    permissions_at,
)

COMMUNITY = CommunityId(uuid4())
NOW = datetime(2026, 3, 2, 15, tzinfo=UTC)
ACCOUNT = uuid4()


def person(account: bool = True, community: CommunityId = COMMUNITY) -> Person:
    return Person(
        id=PersonId(uuid4()),
        community_id=community,
        full_name="Ana Gómez",
        document=Document(DocumentType.CC, "1234567"),
        is_minor=False,
        invited_email=None if account else "ana@example.com",
        created_at=NOW,
        account_id=ACCOUNT if account else None,
    )


def custom(*permissions: Permission, name: str = "Treasurer") -> Role:
    return Role.custom(RoleId(uuid4()), COMMUNITY, name, permissions)


def grant(role: Role, until: datetime | None = None, at: datetime = NOW) -> RoleAssignment:
    return RoleAssignment.grant(AssignmentId(uuid4()), person(), role, ACCOUNT, at, until)


def test_the_administrator_holds_every_permission_and_the_guard_only_the_gate() -> None:
    admin = Role.system_role(RoleId(uuid4()), COMMUNITY, ADMINISTRATOR)
    guard = Role.system_role(RoleId(uuid4()), COMMUNITY, GUARD)
    assert admin.permissions == frozenset(Permission) and admin.system
    assert guard.permissions == {Permission.GATEHOUSE_OPERATE}


def test_a_system_role_keeps_its_permissions() -> None:
    with pytest.raises(RoleRefused, match="keeps its name"):
        Role(RoleId(uuid4()), COMMUNITY, ADMINISTRATOR, frozenset({Permission.UNITS_MANAGE}), True)


@pytest.mark.parametrize("name", ["administrator", "Guard", " guard ", "ADMINISTRATOR"])
def test_a_custom_role_never_takes_a_system_name(name: str) -> None:
    with pytest.raises(RoleRefused, match="system role"):
        custom(Permission.UNITS_MANAGE, name=name)


@pytest.mark.parametrize(
    "name", ["", " Tesorero", "Dos  espacios", "x" * (ROLE_NAME_MAX_LENGTH + 1)]
)
def test_a_role_name_is_clean_and_short(name: str) -> None:
    with pytest.raises(RoleRefused, match="role name"):
        custom(Permission.UNITS_MANAGE, name=name)


def test_a_role_has_at_least_one_permission() -> None:
    with pytest.raises(RoleRefused, match="at least one"):
        custom()


def test_only_a_person_with_an_account_holds_a_role() -> None:
    role = custom(Permission.UNITS_MANAGE)
    with pytest.raises(RoleRefused, match="account"):
        RoleAssignment.grant(AssignmentId(uuid4()), person(account=False), role, ACCOUNT, NOW, None)


def test_a_role_of_another_community_is_refused() -> None:
    role = custom(Permission.UNITS_MANAGE)
    stranger = person(community=CommunityId(uuid4()))
    with pytest.raises(RoleRefused, match="another community"):
        RoleAssignment.grant(AssignmentId(uuid4()), stranger, role, ACCOUNT, NOW, None)


@pytest.mark.parametrize("delta", [timedelta(0), timedelta(seconds=-1)])
def test_an_assignment_ends_after_it_starts(delta: timedelta) -> None:
    with pytest.raises(RoleRefused, match="ends after"):
        grant(custom(Permission.UNITS_MANAGE), until=NOW + delta)


def test_instants_are_utc() -> None:
    local = NOW.astimezone(timezone(timedelta(hours=-5)))
    with pytest.raises(RoleRefused, match="UTC"):
        grant(custom(Permission.UNITS_MANAGE), until=local + timedelta(days=1))


def test_the_range_is_half_open() -> None:
    until = NOW + timedelta(days=30)
    assignment = grant(custom(Permission.UNITS_MANAGE), until=until)
    assert not assignment.active_at(NOW - timedelta(microseconds=1))
    assert assignment.active_at(NOW)
    assert assignment.active_at(until - timedelta(microseconds=1))
    assert not assignment.active_at(until)  # an expired permission does not pass


def test_a_permanent_assignment_never_expires() -> None:
    assert grant(custom(Permission.UNITS_MANAGE)).active_at(NOW + timedelta(days=36500))


def test_ending_an_assignment_closes_it_now() -> None:
    assignment = grant(custom(Permission.UNITS_MANAGE))
    later = NOW + timedelta(days=3)
    ended = assignment.ended(later)
    assert ended.valid_until == later and not ended.active_at(later)
    assert ended.active_at(later - timedelta(microseconds=1))


def test_an_assignment_that_has_not_started_is_cancelled_with_an_empty_range() -> None:
    future = grant(custom(Permission.UNITS_MANAGE), at=NOW + timedelta(days=5))
    cancelled = future.ended(NOW)
    assert cancelled.valid_until == cancelled.valid_from
    assert not cancelled.active_at(NOW + timedelta(days=5))


def test_ending_one_that_already_ended_is_refused() -> None:
    ended = grant(custom(Permission.UNITS_MANAGE), until=NOW + timedelta(days=1))
    with pytest.raises(RoleRefused, match="already ended"):
        ended.ended(NOW + timedelta(days=2))


def test_permissions_are_the_union_of_the_roles_in_force() -> None:
    treasurer = custom(Permission.UNITS_MANAGE, Permission.EVENTS_CONVENE)
    guard = Role.system_role(RoleId(uuid4()), COMMUNITY, GUARD)
    expired = custom(Permission.COMMUNITY_CONFIGURE, name="Old")
    assignments = [
        grant(treasurer),
        grant(guard),
        grant(expired, until=NOW + timedelta(days=1)),
    ]
    at = NOW + timedelta(days=2)
    assert permissions_at([treasurer, guard, expired], assignments, at) == {
        Permission.UNITS_MANAGE,
        Permission.EVENTS_CONVENE,
        Permission.GATEHOUSE_OPERATE,
    }
    assert Permission.COMMUNITY_CONFIGURE in permissions_at(
        [treasurer, guard, expired], assignments, NOW
    )


def test_an_assignment_of_an_unknown_role_grants_nothing() -> None:
    role = custom(Permission.UNITS_MANAGE)
    assert permissions_at([], [grant(role)], NOW) == frozenset()
    other = replace(grant(role), role_id=RoleId(uuid4()))
    assert permissions_at([role], [other], NOW) == frozenset()


def test_the_administrator_role_is_always_permanent() -> None:
    admin = Role.system_role(RoleId(uuid4()), COMMUNITY, ADMINISTRATOR)
    with pytest.raises(RoleRefused, match="always permanent"):
        grant(admin, until=NOW + timedelta(days=1))
    assert grant(admin).valid_until is None
    assert grant(Role.system_role(RoleId(uuid4()), COMMUNITY, GUARD), until=NOW + timedelta(days=1))
