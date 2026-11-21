"""(C) Two simultaneous loads into one community: exactly one wins, the data is one load's set."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_repository import PostgresCommunityRepository
from mi_conjunto.communities.adapters.postgres_unit_repository import PostgresUnitRepository
from mi_conjunto.communities.adapters.tables import CommunityRow
from mi_conjunto.communities.application.load_units import (
    InvalidUnitsLoad,
    LoadInProgress,
    LoadUnits,
    UnitsAlreadyLoaded,
    stage_units,
)
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .test_unit_isolation import new_community

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
HEADER = "tower,number,coefficient"


def load_lines(
    session: Session, community_id: CommunityId, lines: list[str], lock_timeout_ms: int = 5_000
) -> int:
    clock = ManualClock(NOW)
    with stage_units(community_id, lines, clock) as staged:
        return LoadUnits(
            PostgresCommunityRepository(session, lock_timeout_ms),
            PostgresUnitRepository(session),
            clock,
            uuid4,
        )(community_id, staged)


def test_two_simultaneous_loads_of_one_community(session_factory: sessionmaker[Session]) -> None:
    community_id = new_community(session_factory, "900123456-8")
    competitors = 2
    start = Barrier(competitors)
    # Different sets: whichever wins, the survivors must all come from one single load.
    loads = [
        [HEADER, "A,1,60", "A,2,40"],
        [HEADER, "B,1,25", "B,2,25", "B,3,25", "B,4,25"],
    ]

    def load(lines: list[str]) -> str:
        with session_factory() as session:  # own connection per competitor
            set_community_context(session, community_id)
            start.wait()
            try:
                load_lines(session, community_id, lines)
            except UnitsAlreadyLoaded:
                session.rollback()
                return "rejected"
            session.commit()
            return "created"

    with ThreadPoolExecutor(max_workers=competitors) as pool:
        outcomes = sorted(pool.map(load, loads))

    assert outcomes == ["created", "rejected"]
    with session_factory() as session:
        set_community_context(session, community_id)
        stored = {(u.tower, u.number) for u in PostgresUnitRepository(session).list(community_id)}
    assert stored in (
        {("A", "1"), ("A", "2")},
        {("B", "1"), ("B", "2"), ("B", "3"), ("B", "4")},
    )


def test_a_rolled_back_load_does_not_block_a_later_one(
    session_factory: sessionmaker[Session],
) -> None:
    community_id = new_community(session_factory, "900123456-8")
    with session_factory() as session:
        set_community_context(session, community_id)
        try:
            load_lines(session, community_id, [HEADER, "A,1,50"])
        except InvalidUnitsLoad:
            session.rollback()
    with session_factory() as session:
        set_community_context(session, community_id)
        assert load_lines(session, community_id, [HEADER, "A,1,100"]) == 1
        session.commit()


def test_a_second_loader_gives_up_when_the_lock_is_held_too_long(
    session_factory: sessionmaker[Session],
) -> None:
    community_id = new_community(session_factory, "900123456-8")
    with session_factory() as holder:
        holder.execute(
            select(CommunityRow.id).where(CommunityRow.id == community_id).with_for_update()
        )
        with session_factory() as waiter:
            set_community_context(waiter, community_id)
            with pytest.raises(LoadInProgress):
                load_lines(waiter, community_id, [HEADER, "A,1,100"], lock_timeout_ms=200)
