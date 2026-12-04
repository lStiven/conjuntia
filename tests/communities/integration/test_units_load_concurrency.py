"""(C) Simultaneous loads into one community never take its total above 100 %.

Both loads read the community's total under `FOR UPDATE` on the community row, so
the second one sees the first one's units: it either skips them or is rejected.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_repository import PostgresCommunityRepository
from mi_conjunto.communities.adapters.postgres_rules_repository import PostgresRulesRepository
from mi_conjunto.communities.adapters.postgres_unit_repository import PostgresUnitRepository
from mi_conjunto.communities.adapters.tables import CommunityRow
from mi_conjunto.communities.application.load_units import (
    LoadInProgress,
    LoadReport,
    LoadUnits,
    TotalAboveLimit,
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
) -> LoadReport:
    clock = ManualClock(NOW)
    with stage_units(community_id, lines, clock) as staged:
        return LoadUnits(
            PostgresCommunityRepository(session, lock_timeout_ms),
            PostgresUnitRepository(session),
            PostgresRulesRepository(session),
            clock,
            uuid4,
        )(community_id, staged)


def stored_units(
    session_factory: sessionmaker[Session], community_id: CommunityId
) -> dict[tuple[str, str], Decimal]:
    with session_factory() as session:  # fresh session, as the application role
        set_community_context(session, community_id)
        return PostgresUnitRepository(session).coefficients_by_key(community_id)


def race(
    session_factory: sessionmaker[Session], community_id: CommunityId, loads: list[list[str]]
) -> list[str]:
    start = Barrier(len(loads))

    def load(lines: list[str]) -> str:
        with session_factory() as session:  # own connection per competitor
            set_community_context(session, community_id)
            start.wait()
            try:
                report = load_lines(session, community_id, lines)
            except TotalAboveLimit:
                session.rollback()
                return "rejected"
            session.commit()
            return f"created {report.units_created}, skipped {len(report.skipped)}"

    with ThreadPoolExecutor(max_workers=len(loads)) as pool:
        return sorted(pool.map(load, loads))


def test_two_loads_that_together_exceed_100_never_both_land(
    session_factory: sessionmaker[Session],
) -> None:
    community_id = new_community(session_factory, "900123456-8")
    # Each one fits alone (60 and 50); together they would reach 110.
    loads = [
        [HEADER, "A,1,30", "A,2,30"],
        [HEADER, "B,1,25", "B,2,25"],
    ]

    outcomes = race(session_factory, community_id, loads)

    assert outcomes == ["created 2, skipped 0", "rejected"]
    stored = stored_units(session_factory, community_id)
    assert set(stored) in ({("A", "1"), ("A", "2")}, {("B", "1"), ("B", "2")})
    assert sum(stored.values()) <= 100


def test_the_same_file_loaded_twice_at_once_creates_each_unit_once(
    session_factory: sessionmaker[Session],
) -> None:
    community_id = new_community(session_factory, "900123456-8")
    lines = [HEADER, "A,1,40", "A,2,40"]

    outcomes = race(session_factory, community_id, [lines, lines])

    assert outcomes == ["created 0, skipped 2", "created 2, skipped 0"]
    assert stored_units(session_factory, community_id) == {
        ("A", "1"): Decimal(40),
        ("A", "2"): Decimal(40),
    }


def test_a_rolled_back_load_does_not_block_a_later_one(
    session_factory: sessionmaker[Session],
) -> None:
    community_id = new_community(session_factory, "900123456-8")
    with session_factory() as session:
        set_community_context(session, community_id)
        assert load_lines(session, community_id, [HEADER, "A,1,50"]).units_created == 1
        session.rollback()  # e.g. the request failed after phase 2
    with session_factory() as session:
        set_community_context(session, community_id)
        assert load_lines(session, community_id, [HEADER, "A,1,100"]).units_created == 1
        session.commit()
    assert stored_units(session_factory, community_id) == {("A", "1"): Decimal(100)}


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
