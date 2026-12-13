"""(C) Two edits of one role at once are recorded one after the other: the second one's
"before" is what the first one left (residents `CLAUDE.md`, "Editing a role")."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.adapters.postgres_repositories import (
    PostgresGrantors,
    PostgresRoleChangeRepository,
    PostgresRoleRepository,
)
from mi_conjunto.residents.adapters.tables import RoleChangeRow
from mi_conjunto.residents.application.roles import RoleEditing
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.roles import Grantor, Role, RoleForbidden, RoleId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .support import GRANTOR, NOW, linked, new_community, roles

PAUSE = 0.3  # seconds between reading the role and writing: long enough for the other to read


class SlowGet(PostgresRoleRepository):
    """Holds each edit open after it read the role, so that without the role lock both would
    read the same "before". `inside`, when given, is set once the role is read, which is after
    the lock was taken."""

    def __init__(self, session: Session, inside: Event | None = None) -> None:
        super().__init__(session)
        self._inside = inside

    def get(self, community_id: CommunityId, role_id: RoleId) -> Role | None:
        found = super().get(community_id, role_id)
        if self._inside is not None:
            self._inside.set()
        time.sleep(PAUSE)
        return found


def test_an_assignment_waits_for_an_edit_and_is_judged_against_the_edited_role(
    session_factory: sessionmaker[Session],
) -> None:
    """The granter holds `community.configure` (every assignment needs it) and
    `reservations.approve`, so the original role is theirs to grant. An edit that adds
    `units.manage` is open when they assign the role: without the role lock they would judge
    the old role and give its holder a permission they lack."""
    community = new_community(session_factory)
    with session_factory.begin() as session:
        set_community_context(session, community)
        role = roles(session).create_role(
            community, GRANTOR, "Consejo", [Permission.RESERVATIONS_APPROVE]
        )
    holder = linked(session_factory, community)
    granter = Grantor(
        uuid4(),
        None,
        frozenset({Permission.COMMUNITY_CONFIGURE, Permission.RESERVATIONS_APPROVE}),
        False,
    )
    assert granter.may_grant(role)  # only the edited role is refused

    inside_the_lock = Event()

    def edit() -> None:
        with session_factory() as session:
            set_community_context(session, community)
            use = RoleEditing(
                SlowGet(session, inside_the_lock),
                PostgresRoleChangeRepository(session),
                PostgresGrantors(session, ManualClock(NOW)),
                ManualClock(NOW),
            )
            use.edit(
                community,
                GRANTOR,
                role.id,
                [Permission.RESERVATIONS_APPROVE, Permission.UNITS_MANAGE],
            )
            session.commit()

    def assign() -> str:
        assert inside_the_lock.wait(timeout=10), "the edit never reached its lock"
        with session_factory() as session:
            set_community_context(session, community)
            try:
                roles(session).assign(community, granter, holder.id, role.id, None)
            except RoleForbidden:
                session.rollback()
                return "refused"
            session.commit()
            return "assigned"

    with ThreadPoolExecutor(2) as pool:
        editing = pool.submit(edit)
        assigning = pool.submit(assign)
        editing.result()
        outcome = assigning.result()

    assert outcome == "refused"


def test_two_edits_of_one_role_at_once_are_chained_in_its_history(
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)
    with session_factory.begin() as session:
        set_community_context(session, community)
        role = roles(session).create_role(
            community, GRANTOR, "Consejo", [Permission.RESERVATIONS_APPROVE]
        )
    start = Barrier(2)

    def edit(permission: Permission) -> None:
        with session_factory() as session:  # its own connection
            set_community_context(session, community)
            use = RoleEditing(
                SlowGet(session),
                PostgresRoleChangeRepository(session),
                PostgresGrantors(session, ManualClock(NOW)),
                ManualClock(NOW),
            )
            start.wait()
            use.edit(community, GRANTOR, role.id, [permission])
            session.commit()

    with ThreadPoolExecutor(2) as pool:
        futures = [
            pool.submit(edit, Permission.UNITS_MANAGE),
            pool.submit(edit, Permission.EVENTS_CONVENE),
        ]
        for future in futures:
            future.result()

    with session_factory() as session:
        set_community_context(session, community)
        rows = session.scalars(select(RoleChangeRow)).all()
        stored = PostgresRoleRepository(session).get(community, role.id)
    assert len(rows) == 2
    original = ["reservations.approve"]
    first = next(row for row in rows if row.previous_permissions == original)
    second = next(row for row in rows if row is not first)
    # One edit started from the original; the other started from what the first one left.
    assert second.previous_permissions == first.new_permissions
    assert stored is not None
    assert sorted(p.value for p in stored.permissions) == second.new_permissions


def test_edits_of_two_different_roles_the_grantors_depend_on_leave_one_refused(
    session_factory: sessionmaker[Session],
) -> None:
    """Two delegates hold both roles. Each edit takes a permission away from the role the other
    needs to hold what the other edit adds: either order authorises only one of them. With a
    lock per role both pass, because each reads its authority before the other commits; the
    community's lock chains them."""
    community = new_community(session_factory)
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = roles(session)
        first = use.create_role(
            community, GRANTOR, "Uno", [Permission.COMMUNITY_CONFIGURE, Permission.UNITS_MANAGE]
        )
        second = use.create_role(
            community, GRANTOR, "Dos", [Permission.COMMUNITY_CONFIGURE, Permission.EVENTS_CONVENE]
        )
        delegates = []
        for _ in range(2):
            person = linked(session_factory, community)
            use.assign(community, GRANTOR, person.id, first.id, None)
            use.assign(community, GRANTOR, person.id, second.id, None)
            delegates.append(
                Grantor(
                    person.account_id or uuid4(),
                    person.id,
                    frozenset(
                        {
                            Permission.COMMUNITY_CONFIGURE,
                            Permission.UNITS_MANAGE,
                            Permission.EVENTS_CONVENE,
                        }
                    ),
                    False,
                )
            )
    start = Barrier(2)

    def edit(grantor: Grantor, role: Role, permissions: list[Permission]) -> str:
        with session_factory() as session:
            set_community_context(session, community)
            use = RoleEditing(
                SlowGet(session),
                PostgresRoleChangeRepository(session),
                PostgresGrantors(session, ManualClock(NOW)),
                ManualClock(NOW),
            )
            start.wait()
            try:
                use.edit(community, grantor, role.id, permissions)
            except RoleForbidden:
                session.rollback()
                return "refused"
            session.commit()
            return "edited"

    with ThreadPoolExecutor(2) as pool:
        outcomes = sorted(
            pool.map(
                lambda args: edit(*args),
                [
                    (
                        delegates[0],
                        first,
                        [Permission.COMMUNITY_CONFIGURE, Permission.EVENTS_CONVENE],
                    ),
                    (
                        delegates[1],
                        second,
                        [Permission.COMMUNITY_CONFIGURE, Permission.UNITS_MANAGE],
                    ),
                ],
            )
        )

    assert outcomes == ["edited", "refused"]
