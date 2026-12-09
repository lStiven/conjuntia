"""(C) Two staff registrations at once never pass the community's hourly cap (residents
`CLAUDE.md`, "Staff without a unit"): the count and the insert run under a per-community lock."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.adapters import postgres_repositories
from mi_conjunto.residents.adapters.postgres_repositories import PostgresChangeLog
from mi_conjunto.residents.application.ports import StaffBusy
from mi_conjunto.residents.application.staff import RegisterStaff
from mi_conjunto.residents.domain.person import DocumentType
from mi_conjunto.residents.domain.staff import STAFF_PER_HOUR, StaffLimitReached
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .support import ADMIN, NOW, new_community, people

PAUSE = 0.3  # seconds between counting and writing: long enough for the other to count too


class SlowCount(PostgresChangeLog):
    """Holds each decision open after it counted, so that without the lock both would count
    19 before either writes the 20th."""

    def staff_registered_since(self, community_id: CommunityId, since: datetime) -> list[datetime]:
        found = super().staff_registered_since(community_id, since)
        time.sleep(PAUSE)
        return found


def _register(session: Session, community: CommunityId, n: int, log: PostgresChangeLog) -> None:
    clock = ManualClock(NOW)
    RegisterStaff(people(session, clock), log, clock)(
        community,
        ADMIN,
        full_name=f"Portero {n}",
        document_type=DocumentType.CC,
        document_number=f"8000{n:04d}",
        email=f"p{n}@example.com",
    )


def test_the_staff_lock_gives_up_with_staff_busy_instead_of_waiting_forever(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(postgres_repositories, "ROLE_LOCK_TIMEOUT_MS", 200)
    community = new_community(session_factory)
    with session_factory() as holder:
        set_community_context(holder, community)
        PostgresChangeLog(holder).lock_staff(community)
        with session_factory() as waiter:
            set_community_context(waiter, community)
            with pytest.raises(StaffBusy):
                PostgresChangeLog(waiter).lock_staff(community)
        holder.rollback()


def test_the_staff_lock_restores_the_transactions_own_lock_timeout(
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)
    with session_factory() as session:
        set_community_context(session, community)
        session.execute(text("SELECT set_config('lock_timeout', '1234ms', true)"))
        PostgresChangeLog(session).lock_staff(community)
        assert session.scalar(text("SELECT current_setting('lock_timeout')")) == "1234ms"
        session.rollback()


def test_two_registrations_racing_for_the_last_place_of_the_hour_leave_one(
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)
    with session_factory.begin() as session:
        set_community_context(session, community)
        for n in range(STAFF_PER_HOUR - 1):
            _register(session, community, n, PostgresChangeLog(session))
    start = Barrier(2)

    def race(n: int) -> str:
        with session_factory() as session:  # its own connection
            set_community_context(session, community)
            start.wait()
            try:
                _register(session, community, n, SlowCount(session))
            except StaffLimitReached:
                session.rollback()
                return "refused"
            session.commit()
            return "registered"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(pool.map(race, [100, 101]))

    assert outcomes == ["refused", "registered"]
    with session_factory() as session:
        set_community_context(session, community)
        logged = session.execute(
            text("SELECT count(*) FROM residents.change_log WHERE action = 'staff_registered'")
        ).scalar_one()
    assert logged == STAFF_PER_HOUR
