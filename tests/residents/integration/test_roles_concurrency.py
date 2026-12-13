"""(C) The last administrator of a community is never removed (residents `CLAUDE.md`)."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.adapters.postgres_repositories import (
    PostgresAssignmentRepository,
    PostgresGrantors,
    PostgresPersonRepository,
    PostgresRoleRepository,
)
from mi_conjunto.residents.adapters.tables import RoleAssignmentRow
from mi_conjunto.residents.application.ports import LastAdministrator
from mi_conjunto.residents.application.roles import Roles
from mi_conjunto.residents.domain.roles import ADMINISTRATOR, AssignmentId, RoleId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .support import GRANTOR, NOW, linked, new_community, roles

PAUSE = 0.3  # seconds between counting and writing: long enough for the other to count too


class SlowCount(PostgresAssignmentRepository):
    """Holds each decision open after it counted, so that without the role lock both would
    count two administrators before either ends one."""

    def active_count(self, community_id: CommunityId, role_id: RoleId, now: datetime) -> int:
        count = super().active_count(community_id, role_id, now)
        time.sleep(PAUSE)
        return count


def test_two_administrators_ending_each_other_at_once_leave_one(
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)
    with session_factory.begin() as session:
        set_community_context(session, community)
        admin_role = roles(session).seed_system_roles(community)[ADMINISTRATOR].id
        use = roles(session)
        assignments = [
            use.assign(community, GRANTOR, linked(session_factory, community).id, admin_role, None)
            for _ in range(2)
        ]
    start = Barrier(2)

    def end(assignment_id: AssignmentId) -> str:
        with session_factory() as session:  # its own connection
            set_community_context(session, community)
            use = Roles(
                PostgresPersonRepository(session),
                PostgresRoleRepository(session),
                SlowCount(session),
                PostgresGrantors(session, ManualClock(NOW)),
                ManualClock(NOW),
            )
            start.wait()
            try:
                use.end(community, GRANTOR, assignment_id)
            except LastAdministrator:
                session.rollback()
                return "refused"
            session.commit()
            return "ended"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(pool.map(end, [a.id for a in assignments]))

    assert outcomes == ["ended", "refused"]
    assert active_administrators(session_factory, community) == 1


def active_administrators(session_factory: sessionmaker[Session], community: CommunityId) -> int:
    with session_factory() as session:
        set_community_context(session, community)
        rows = session.scalars(select(RoleAssignmentRow)).all()
    return sum(1 for r in rows if r.valid_until is None)
