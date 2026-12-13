"""Roles and assignments against PostgreSQL, as the application role (M8.2)."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.adapters import postgres_repositories
from mi_conjunto.residents.adapters.postgres_repositories import (
    PostgresAssignmentRepository,
    PostgresGrantors,
    PostgresRoleChangeRepository,
    PostgresRoleRepository,
)
from mi_conjunto.residents.adapters.tables import RoleAssignmentRow, RoleRow
from mi_conjunto.residents.application.ports import (
    AssignmentConflict,
    AssignmentNotFound,
    DuplicateRole,
    LastAdministrator,
    RoleBusy,
    RoleNotFound,
)
from mi_conjunto.residents.application.roles import RoleEditing
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.person import Person
from mi_conjunto.residents.domain.roles import (
    ADMINISTRATOR,
    GUARD,
    AssignmentId,
    Grantor,
    RoleAssignment,
    RoleForbidden,
    RoleId,
    RoleRefused,
)
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .support import ADMIN, GRANTOR, NOW, linked, new_community, register, roles

INSUFFICIENT_PRIVILEGE = "42501"


@pytest.fixture
def community(session_factory: sessionmaker[Session]) -> CommunityId:
    return new_community(session_factory)


def seed(session_factory: sessionmaker[Session], community: CommunityId) -> dict[str, RoleId]:
    with session_factory.begin() as session:
        set_community_context(session, community)
        return {name: role.id for name, role in roles(session).seed_system_roles(community).items()}


def test_the_system_roles_are_seeded_once_and_idempotently(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    first, second = seed(session_factory, community), seed(session_factory, community)
    assert first == second and set(first) == {ADMINISTRATOR, GUARD}
    with session_factory() as session:
        set_community_context(session, community)
        rows = session.scalars(select(RoleRow).order_by(RoleRow.name)).all()
    assert [(r.name, r.system) for r in rows] == [(ADMINISTRATOR, True), (GUARD, True)]
    assert sorted(rows[0].permissions) == sorted(p.value for p in Permission)


def test_each_community_has_its_own_roles(session_factory: sessionmaker[Session]) -> None:
    a, b = new_community(session_factory), new_community(session_factory, "800197268-4")
    assert set(seed(session_factory, a).values()).isdisjoint(seed(session_factory, b).values())


def test_a_custom_role_is_unique_by_name_in_any_case(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    with session_factory.begin() as session:
        set_community_context(session, community)
        roles(session).create_role(community, GRANTOR, "Tesorero", [Permission.UNITS_MANAGE])
    with session_factory.begin() as session, pytest.raises(DuplicateRole):
        set_community_context(session, community)
        roles(session).create_role(community, GRANTOR, "tesorero", [Permission.EVENTS_CONVENE])


def test_the_same_name_in_two_communities_is_fine(session_factory: sessionmaker[Session]) -> None:
    for nit in ("900123456-8", "800197268-4"):
        c = new_community(session_factory, nit)
        with session_factory.begin() as session:
            set_community_context(session, c)
            roles(session).create_role(c, GRANTOR, "Tesorero", [Permission.UNITS_MANAGE])
        with session_factory() as session:
            set_community_context(session, c)
            names = session.scalars(select(RoleRow.name)).all()
        assert names == ["Tesorero"]  # written in this community, and only here


def test_a_role_is_assigned_and_ended(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    ids = seed(session_factory, community)
    first, second = linked(session_factory, community), linked(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = roles(session)
        use.assign(community, GRANTOR, first.id, ids[ADMINISTRATOR], None)
        keeper = use.assign(community, GRANTOR, second.id, ids[ADMINISTRATOR], None)
    with session_factory.begin() as session:
        set_community_context(session, community)
        ended = roles(session).end(community, GRANTOR, keeper.id)
    assert ended.valid_until == NOW
    with session_factory() as session:
        set_community_context(session, community)
        row = session.scalars(
            select(RoleAssignmentRow).where(RoleAssignmentRow.id == keeper.id)
        ).one()
    assert (row.valid_until, row.ended_by) == (NOW, ADMIN)


def test_a_person_without_an_account_holds_no_role(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    ids = seed(session_factory, community)
    invited = register(session_factory, community)
    with session_factory.begin() as session, pytest.raises(RoleRefused, match="account"):
        set_community_context(session, community)
        roles(session).assign(community, GRANTOR, invited.id, ids[GUARD], None)


def test_the_same_role_twice_at_once_conflicts(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    ids = seed(session_factory, community)
    person = linked(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        roles(session).assign(community, GRANTOR, person.id, ids[GUARD], None)
    with session_factory.begin() as session, pytest.raises(AssignmentConflict):
        set_community_context(session, community)
        roles(session).assign(community, GRANTOR, person.id, ids[GUARD], NOW + timedelta(days=5))


def test_the_last_administrator_is_never_ended(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    ids = seed(session_factory, community)
    only = linked(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        assignment = roles(session).assign(community, GRANTOR, only.id, ids[ADMINISTRATOR], None)
    with session_factory.begin() as session, pytest.raises(LastAdministrator):
        set_community_context(session, community)
        roles(session).end(community, GRANTOR, assignment.id)


def test_a_guard_may_always_be_ended(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    ids = seed(session_factory, community)
    person = linked(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        assignment = roles(session).assign(community, GRANTOR, person.id, ids[GUARD], None)
    with session_factory.begin() as session:
        set_community_context(session, community)
        roles(session).end(community, GRANTOR, assignment.id)
    with session_factory() as session:
        set_community_context(session, community)
        row = session.scalars(
            select(RoleAssignmentRow).where(RoleAssignmentRow.id == assignment.id)
        ).one()
    assert row.ended_by == GRANTOR.account_id and row.valid_until is not None


# Isolation between communities.


def test_another_communitys_role_person_or_assignment_is_not_found(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    other = new_community(session_factory, "800197268-4")
    ids, person = seed(session_factory, community), linked(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        assignment = roles(session).assign(community, GRANTOR, person.id, ids[GUARD], None)
    with session_factory.begin() as session:
        set_community_context(session, other)
        use = roles(session)
        with pytest.raises(RoleNotFound):
            use.assign(other, GRANTOR, person.id, ids[GUARD], None)
        with pytest.raises(AssignmentNotFound):
            use.end(other, GRANTOR, assignment.id)


def test_nothing_is_visible_without_the_context_or_in_another_community(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    other = new_community(session_factory, "800197268-4")
    ids, person = seed(session_factory, community), linked(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        roles(session).assign(community, GRANTOR, person.id, ids[GUARD], None)
    for context in (None, other):
        with session_factory() as session:
            if context is not None:
                set_community_context(session, context)
            assert session.scalars(select(RoleRow)).all() == []
            assert session.scalars(select(RoleAssignmentRow)).all() == []


def test_a_write_with_another_communitys_id_is_rejected(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    other = new_community(session_factory, "800197268-4")
    with session_factory.begin() as session, pytest.raises(DBAPIError) as raised:
        set_community_context(session, other)
        session.add(
            RoleRow(
                id=uuid4(),
                community_id=community,
                name="X",
                permissions=["units.manage"],
                system=False,
            )
        )
        session.flush()
    assert getattr(raised.value.orig, "sqlstate", None) == INSUFFICIENT_PRIVILEGE


def test_roles_are_never_rewritten_and_assignments_never_deleted(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    ids, person = seed(session_factory, community), linked(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        roles(session).assign(community, GRANTOR, person.id, ids[GUARD], None)
    statements = [
        (update(RoleRow).values(name="Hacked")),
        (delete(RoleRow)),
        (delete(RoleAssignmentRow)),
    ]
    for statement in statements:
        with session_factory.begin() as session, pytest.raises(DBAPIError) as raised:
            set_community_context(session, community)
            session.execute(statement)
        assert getattr(raised.value.orig, "sqlstate", None) == INSUFFICIENT_PRIVILEGE


@pytest.mark.parametrize(
    ("permissions", "name"),
    [
        ([], "empty"),
        (["root.everything"], "unknown"),
        (["units.manage"], " padded"),
        (["units.manage"], "a  b"),
    ],
)
def test_the_database_refuses_what_the_domain_would(
    session_factory: sessionmaker[Session],
    community: CommunityId,
    permissions: list[str],
    name: str,
) -> None:
    with session_factory.begin() as session, pytest.raises(DBAPIError) as raised:
        set_community_context(session, community)
        session.add(
            RoleRow(
                id=uuid4(), community_id=community, name=name, permissions=permissions, system=False
            )
        )
        session.flush()
    assert getattr(raised.value.orig, "sqlstate", None) == "23514"  # check_violation


def test_an_unknown_assignment_id_is_not_found(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    with session_factory.begin() as session, pytest.raises(AssignmentNotFound):
        set_community_context(session, community)
        roles(session).end(community, GRANTOR, AssignmentId(UUID(int=7)))


def test_a_second_end_of_the_same_assignment_does_not_rewrite_the_first(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    """Two requests read the assignment open; the second UPDATE finds it already ended and
    changes nothing, so the first record of who ended it, and when, stands."""
    ids, person = seed(session_factory, community), linked(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        assignment = roles(session).assign(community, GRANTOR, person.id, ids[GUARD], None)
    first, second = uuid4(), uuid4()
    with session_factory.begin() as session:
        set_community_context(session, community)
        ended = assignment.ended(NOW)
        assert PostgresAssignmentRepository(session).end(ended, first, NOW)
    with session_factory.begin() as session:
        set_community_context(session, community)
        # At the very instant it was ended it is already closed: the boundary is exclusive.
        assert not PostgresAssignmentRepository(session).end(assignment.ended(NOW), second, NOW)
        later = assignment.ended(NOW + timedelta(days=9))
        assert not PostgresAssignmentRepository(session).end(later, second, NOW + timedelta(days=9))
        row = session.scalars(
            select(RoleAssignmentRow).where(RoleAssignmentRow.id == assignment.id)
        ).one()
        assert (row.valid_until, row.ended_by) == (NOW, first)


def test_seeding_fails_closed_when_a_custom_role_took_a_system_name(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    with session_factory.begin() as session:
        set_community_context(session, community)
        session.add(
            RoleRow(
                id=uuid4(),
                community_id=community,
                name="administrator",
                permissions=["units.manage"],
                system=False,
            )
        )
    with session_factory.begin() as session, pytest.raises(RoleRefused, match="not the system"):
        set_community_context(session, community)
        roles(session).seed_system_roles(community)


def test_an_assignment_changes_only_when_it_ends(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    """Who it is for, the role and its start are audit facts: the application role may write
    only `valid_until` and `ended_by`."""
    ids, person = seed(session_factory, community), linked(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        roles(session).assign(community, GRANTOR, person.id, ids[GUARD], None)
    for values in ({"granted_by": uuid4()}, {"valid_from": NOW}, {"person_id": uuid4()}):
        with session_factory.begin() as session, pytest.raises(DBAPIError) as raised:
            set_community_context(session, community)
            session.execute(update(RoleAssignmentRow).values(**values))
        assert getattr(raised.value.orig, "sqlstate", None) == INSUFFICIENT_PRIVILEGE


def test_ending_an_ended_assignment_is_refused(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    ids, person = seed(session_factory, community), linked(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        assignment = roles(session).assign(community, GRANTOR, person.id, ids[GUARD], None)
    with session_factory.begin() as session:
        set_community_context(session, community)
        roles(session).end(community, GRANTOR, assignment.id)
    clock = ManualClock(NOW + timedelta(days=1))
    with session_factory.begin() as session, pytest.raises(RoleRefused, match="already ended"):
        set_community_context(session, community)
        roles(session, clock).end(community, GRANTOR, assignment.id)


def test_an_administrator_who_has_not_started_does_not_count(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    ids = seed(session_factory, community)
    current, future = linked(session_factory, community), linked(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        keep = roles(session).assign(community, GRANTOR, current.id, ids[ADMINISTRATOR], None)
        scheduled = RoleAssignment(
            id=AssignmentId(uuid4()),
            community_id=community,
            person_id=future.id,
            role_id=ids[ADMINISTRATOR],
            granted_by=ADMIN,
            valid_from=NOW + timedelta(days=3),
            valid_until=None,
        )
        PostgresAssignmentRepository(session).add(scheduled)
    with session_factory.begin() as session, pytest.raises(LastAdministrator):
        set_community_context(session, community)
        roles(session).end(community, GRANTOR, keep.id)
    # Cancelling the scheduled one leaves the current administrator untouched: allowed.
    with session_factory.begin() as session:
        set_community_context(session, community)
        cancelled = roles(session).end(community, GRANTOR, scheduled.id)
    assert cancelled.valid_until == cancelled.valid_from


@pytest.mark.parametrize(
    "values",
    [
        {"valid_until": NOW - timedelta(days=1)},  # ends before it starts
        {"ended_by": UUID(int=9)},  # who ended it, but no end
    ],
)
def test_the_database_refuses_a_broken_assignment(
    session_factory: sessionmaker[Session], community: CommunityId, values: dict[str, object]
) -> None:
    ids, person = seed(session_factory, community), linked(session_factory, community)
    row = {
        "id": uuid4(),
        "community_id": community,
        "person_id": person.id,
        "role_id": ids[GUARD],
        "granted_by": ADMIN,
        "valid_from": NOW,
        "valid_until": None,
    } | values
    with session_factory.begin() as session, pytest.raises(DBAPIError) as raised:
        set_community_context(session, community)
        session.add(RoleAssignmentRow(**row))
        session.flush()
    assert getattr(raised.value.orig, "sqlstate", None) == "23514"


def test_the_role_lock_gives_up_with_role_busy_instead_of_waiting_forever(
    session_factory: sessionmaker[Session],
    community: CommunityId,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(postgres_repositories, "ROLE_LOCK_TIMEOUT_MS", 200)
    role_id = seed(session_factory, community)[ADMINISTRATOR]
    with session_factory() as holder:
        set_community_context(holder, community)
        assert PostgresRoleRepository(holder).lock(community, role_id)
        with session_factory() as waiter:
            set_community_context(waiter, community)
            with pytest.raises(RoleBusy):
                PostgresRoleRepository(waiter).lock(community, role_id)
        holder.rollback()


def holder(
    session_factory: sessionmaker[Session],
    community: CommunityId,
    person: Person,
    *permissions: Permission,
) -> Grantor:
    """The person really holds a role with those permissions: the use cases read what a
    grantor holds again inside the transaction, so a made-up `Grantor` would hold nothing."""
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = roles(session)
        role = use.create_role(community, GRANTOR, f"Holder {uuid4().hex[:8]}", permissions)
        use.assign(community, GRANTOR, person.id, role.id, None)
    return Grantor(person.account_id or uuid4(), person.id, frozenset(permissions), False)


def test_nobody_grants_a_permission_they_do_not_hold(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    council = holder(
        session_factory,
        community,
        linked(session_factory, community),
        Permission.COMMUNITY_CONFIGURE,
    )
    with session_factory.begin() as session:
        set_community_context(session, community)
        roles(session).create_role(community, council, "Editor", [Permission.COMMUNITY_CONFIGURE])
    with session_factory.begin() as session, pytest.raises(RoleForbidden):
        set_community_context(session, community)
        roles(session).create_role(
            community,
            council,
            "Everything",
            [Permission.COMMUNITY_CONFIGURE, Permission.UNITS_MANAGE],
        )


def test_only_an_administrator_assigns_or_ends_administrator(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    ids = seed(session_factory, community)
    member, target = linked(session_factory, community), linked(session_factory, community)
    council = holder(
        session_factory, community, member, *Permission
    )  # every permission, but not the administrator role
    with session_factory.begin() as session, pytest.raises(RoleForbidden):
        set_community_context(session, community)
        roles(session).assign(community, council, target.id, ids[ADMINISTRATOR], None)
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = roles(session)
        one = use.assign(community, GRANTOR, target.id, ids[ADMINISTRATOR], None)
        use.assign(
            community, GRANTOR, linked(session_factory, community).id, ids[ADMINISTRATOR], None
        )
    with session_factory.begin() as session, pytest.raises(RoleForbidden):
        set_community_context(session, community)
        roles(session).end(community, council, one.id)


def test_nobody_assigns_a_role_to_themselves(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    ids = seed(session_factory, community)
    person = linked(session_factory, community)
    with session_factory.begin() as session, pytest.raises(RoleForbidden, match="themselves"):
        set_community_context(session, community)
        roles(session).assign(
            community,
            holder(
                session_factory,
                community,
                person,
                Permission.COMMUNITY_CONFIGURE,
                Permission.GATEHOUSE_OPERATE,
            ),
            person.id,
            ids[GUARD],
            None,
        )


def test_a_delegate_cannot_end_the_assignment_of_a_role_with_permissions_they_do_not_hold(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    """Ending revokes access, so it needs what granting needs (author, 2026-12-08): a delegate
    with only `community.configure` cannot end someone's `units.manage` assignment (the route
    runs the same `Roles.end` and answers 403), while one who holds the permissions can."""
    seed(session_factory, community)
    delegate = holder(
        session_factory,
        community,
        linked(session_factory, community),
        Permission.COMMUNITY_CONFIGURE,
    )
    target = linked(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = roles(session)
        staff = use.create_role(community, GRANTOR, "Staff", [Permission.UNITS_MANAGE])
        assignment = use.assign(community, GRANTOR, target.id, staff.id, None)
    assert not delegate.may_grant(staff)  # they could not have granted it

    with session_factory.begin() as session, pytest.raises(RoleForbidden):
        set_community_context(session, community)
        roles(session).end(community, delegate, assignment.id)
    with session_factory() as session:  # nothing changed
        set_community_context(session, community)
        row = session.scalars(
            select(RoleAssignmentRow).where(RoleAssignmentRow.id == assignment.id)
        ).one()
    assert row.valid_until is None and row.ended_by is None

    equal = holder(
        session_factory,
        community,
        linked(session_factory, community),
        Permission.COMMUNITY_CONFIGURE,
        Permission.UNITS_MANAGE,
    )
    with session_factory.begin() as session:
        set_community_context(session, community)
        ended = roles(session).end(community, equal, assignment.id)
    assert ended.valid_until is not None


def test_a_grantor_whose_permission_was_taken_away_after_the_request_read_it_is_refused(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    """The request read the delegate's permissions, then another administrator edited the role
    that gave them `units.manage`. Editing a second role to hold `units.manage` is judged with
    what the delegate holds now, not with the copy the request took: the edit would hand a
    permission the delegate no longer has to everyone holding that role."""
    seed(session_factory, community)
    person = linked(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = roles(session)
        source = use.create_role(
            community,
            GRANTOR,
            "Source",
            [Permission.COMMUNITY_CONFIGURE, Permission.UNITS_MANAGE],
        )
        target = use.create_role(community, GRANTOR, "Target", [Permission.COMMUNITY_CONFIGURE])
        use.assign(community, GRANTOR, person.id, source.id, None)
    copy_of_the_request = Grantor(
        person.account_id or uuid4(),
        person.id,
        frozenset({Permission.COMMUNITY_CONFIGURE, Permission.UNITS_MANAGE}),
        False,
    )
    with session_factory.begin() as session:  # the other administrator's edit commits
        set_community_context(session, community)
        RoleEditing(
            PostgresRoleRepository(session),
            PostgresRoleChangeRepository(session),
            PostgresGrantors(session, ManualClock(NOW)),
            ManualClock(NOW),
        ).edit(community, GRANTOR, source.id, [Permission.COMMUNITY_CONFIGURE])

    with session_factory.begin() as session, pytest.raises(RoleForbidden):
        set_community_context(session, community)
        RoleEditing(
            PostgresRoleRepository(session),
            PostgresRoleChangeRepository(session),
            PostgresGrantors(session, ManualClock(NOW)),
            ManualClock(NOW),
        ).edit(
            community,
            copy_of_the_request,
            target.id,
            [Permission.COMMUNITY_CONFIGURE, Permission.UNITS_MANAGE],
        )
    with session_factory.begin() as session:
        set_community_context(session, community)
        staff = roles(session).create_role(community, GRANTOR, "Staff", [Permission.UNITS_MANAGE])
    with session_factory.begin() as session, pytest.raises(RoleForbidden):  # assigning, too
        set_community_context(session, community)
        roles(session).assign(
            community, copy_of_the_request, linked(session_factory, community).id, staff.id, None
        )


def test_a_grantor_who_lost_community_configure_after_the_request_is_refused(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    """The route checked `community.configure` on a copy read before the lock. If another
    administrator took it away meanwhile (by editing a different role), the change is refused
    even when the target role holds nothing the grantor lacks."""
    seed(session_factory, community)
    person = linked(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = roles(session)
        source = use.create_role(
            community,
            GRANTOR,
            "Source",
            [Permission.COMMUNITY_CONFIGURE, Permission.UNITS_MANAGE],
        )
        target = use.create_role(community, GRANTOR, "Target", [Permission.UNITS_MANAGE])
        use.assign(community, GRANTOR, person.id, source.id, None)
    copy_of_the_request = Grantor(
        person.account_id or uuid4(),
        person.id,
        frozenset({Permission.COMMUNITY_CONFIGURE, Permission.UNITS_MANAGE}),
        False,
    )
    with session_factory.begin() as session:  # the other administrator's edit commits
        set_community_context(session, community)
        RoleEditing(
            PostgresRoleRepository(session),
            PostgresRoleChangeRepository(session),
            PostgresGrantors(session, ManualClock(NOW)),
            ManualClock(NOW),
        ).edit(community, GRANTOR, source.id, [Permission.UNITS_MANAGE])

    with session_factory.begin() as session, pytest.raises(RoleForbidden, match="configure"):
        set_community_context(session, community)
        RoleEditing(
            PostgresRoleRepository(session),
            PostgresRoleChangeRepository(session),
            PostgresGrantors(session, ManualClock(NOW)),
            ManualClock(NOW),
        ).edit(community, copy_of_the_request, target.id, [Permission.UNITS_MANAGE])
