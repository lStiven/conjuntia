"""(C) Two edits of one role at once are recorded one after the other: the second one's
"before" is what the first one left (residents `CLAUDE.md`, "Editing a role")."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.adapters.postgres_repositories import (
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
    read the same "before"."""

    def get(self, community_id: CommunityId, role_id: RoleId) -> Role | None:
        found = super().get(community_id, role_id)
        time.sleep(PAUSE)
        return found


def test_an_assignment_waits_for_an_edit_and_is_judged_against_the_edited_role(
    session_factory: sessionmaker[Session],
) -> None:
    """The granter holds only `reservations.approve`. An edit that adds `units.manage` is open
    when they assign the role: without the role lock they would judge the old role and give its
    holder a permission they lack."""
    community = new_community(session_factory)
    with session_factory.begin() as session:
        set_community_context(session, community)
        role = roles(session).create_role(
            community, GRANTOR, "Consejo", [Permission.RESERVATIONS_APPROVE]
        )
    holder = linked(session_factory, community)
    granter = Grantor(uuid4(), None, frozenset({Permission.RESERVATIONS_APPROVE}), False)

    def edit() -> None:
        with session_factory() as session:
            set_community_context(session, community)
            use = RoleEditing(
                SlowGet(session), PostgresRoleChangeRepository(session), ManualClock(NOW)
            )
            use.edit(
                community,
                GRANTOR,
                role.id,
                [Permission.RESERVATIONS_APPROVE, Permission.UNITS_MANAGE],
            )
            session.commit()

    def assign() -> str:
        time.sleep(PAUSE / 3)  # the edit is already inside its lock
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
                SlowGet(session), PostgresRoleChangeRepository(session), ManualClock(NOW)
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
