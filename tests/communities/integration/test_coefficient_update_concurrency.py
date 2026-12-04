"""(C) Simultaneous coefficient changes never take a community's total above 100 %.

Loads and updates read the total under `FOR UPDATE` on the community row, so the
second operation always sees the first one's committed result.

Each competitor waits after reading the community's units until the other has read
them too. Without the lock both read the same total and both write, so the test
fails; with it the second one is blocked on the lock, the wait times out, and the
first one commits before the second one reads.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from decimal import Decimal
from threading import Barrier, BrokenBarrierError
from typing import Final
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_coefficient_change_repository import (
    PostgresCoefficientChangeRepository,
)
from mi_conjunto.communities.adapters.postgres_repository import PostgresCommunityRepository
from mi_conjunto.communities.adapters.postgres_rules_repository import PostgresRulesRepository
from mi_conjunto.communities.adapters.postgres_unit_repository import PostgresUnitRepository
from mi_conjunto.communities.adapters.tables import CoefficientChangeRow
from mi_conjunto.communities.application.load_units import (
    LoadInProgress,
    LoadUnits,
    TotalAboveLimit,
    stage_units,
)
from mi_conjunto.communities.application.update_coefficients import (
    UpdateCoefficients,
    UpdateUnitCoefficient,
)
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.unit import Unit, UnitId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .test_unit_isolation import NOW, new_community
from .test_units_load_concurrency import HEADER, load_lines, stored_units

ACCOUNT = UUID("00000000-0000-4000-8000-0000000000aa")
# How long a competitor waits for the other to read too; the lock makes it time out.
READ_OVERLAP_SECONDS: Final = 1.0


class OverlappingReads(PostgresUnitRepository):
    """Holds each competitor after it reads the community's units until all have read."""

    def __init__(self, session: Session, read: Barrier) -> None:
        super().__init__(session)
        self._read = read

    def list(self, community_id: CommunityId) -> list[Unit]:
        units = super().list(community_id)
        self._meet()
        return units

    def coefficients_by_key(self, community_id: CommunityId) -> dict[tuple[str, str], Decimal]:
        coefficients = super().coefficients_by_key(community_id)
        self._meet()
        return coefficients

    def _meet(self) -> None:
        # Broken when the other competitor is held by the lock (or already broke it).
        with suppress(BrokenBarrierError):
            self._read.wait(timeout=READ_OVERLAP_SECONDS)


def community_with(
    session_factory: sessionmaker[Session], lines: list[str]
) -> tuple[CommunityId, dict[tuple[str, str], UnitId]]:
    community_id = new_community(session_factory, "900123456-8")
    with session_factory() as session:
        set_community_context(session, community_id)
        load_lines(session, community_id, [HEADER, *lines])
        session.commit()
        ids = {
            (u.tower, u.number): u.id for u in PostgresUnitRepository(session).list(community_id)
        }
    return community_id, ids


Operation = Callable[[Session, Barrier], object]


def update_one(community_id: CommunityId, unit_id: UnitId, value: str) -> Operation:
    def run(session: Session, read: Barrier) -> object:
        return UpdateUnitCoefficient(
            PostgresCommunityRepository(session),
            OverlappingReads(session, read),
            PostgresRulesRepository(session),
            PostgresCoefficientChangeRepository(session),
            ManualClock(NOW),
            uuid4,
        )(community_id, unit_id, Decimal(value), ACCOUNT)

    return run


def race(
    session_factory: sessionmaker[Session],
    community_id: CommunityId,
    operations: list[Operation],
) -> list[str]:
    start, read = Barrier(len(operations)), Barrier(len(operations))

    def run(operation: Operation) -> str:
        with session_factory() as session:  # own connection per competitor
            set_community_context(session, community_id)
            start.wait()
            try:
                operation(session, read)
            except TotalAboveLimit:
                session.rollback()
                return "rejected"
            session.commit()
            return "accepted"

    with ThreadPoolExecutor(max_workers=len(operations)) as pool:
        return list(pool.map(run, operations))


def audit_count(session_factory: sessionmaker[Session], community_id: CommunityId) -> int:
    with session_factory() as session:
        set_community_context(session, community_id)
        count = session.scalar(select(func.count()).select_from(CoefficientChangeRow))
    assert count is not None
    return count


def test_a_load_and_an_update_at_once_never_exceed_100(
    session_factory: sessionmaker[Session],
) -> None:
    community_id, ids = community_with(session_factory, ["A,1,40", "A,2,30"])  # total 70
    # Alone, each fits: the load reaches 95 and the update 80. Together they would be 105.
    clock = ManualClock(NOW)
    # Staged before the race, so both competitors reach the database at the same moment.
    with stage_units(community_id, [HEADER, "B,1,25"], clock) as staged:

        def load(session: Session, read: Barrier) -> object:
            return LoadUnits(
                PostgresCommunityRepository(session),
                OverlappingReads(session, read),
                PostgresRulesRepository(session),
                clock,
            )(community_id, staged)

        outcomes = race(
            session_factory, community_id, [load, update_one(community_id, ids[("A", "1")], "50")]
        )

    assert sorted(outcomes) == ["accepted", "rejected"]
    stored = stored_units(session_factory, community_id)
    assert sum(stored.values()) <= 100
    if outcomes[0] == "accepted":  # the load won: B1 exists and A1 kept its coefficient
        assert stored == {("A", "1"): 40, ("A", "2"): 30, ("B", "1"): 25}
        assert audit_count(session_factory, community_id) == 0
    else:  # the update won: no B1, A1 raised and audited
        assert stored == {("A", "1"): 50, ("A", "2"): 30}
        assert audit_count(session_factory, community_id) == 1


def test_two_raises_at_once_never_exceed_100(session_factory: sessionmaker[Session]) -> None:
    community_id, ids = community_with(session_factory, ["A,1,40", "A,2,30", "B,1,20"])  # 90
    # Alone, each fits: 95 and 96. Together they would be 101.
    outcomes = race(
        session_factory,
        community_id,
        [
            update_one(community_id, ids[("A", "1")], "45"),
            update_one(community_id, ids[("A", "2")], "36"),
        ],
    )

    assert sorted(outcomes) == ["accepted", "rejected"]
    stored = stored_units(session_factory, community_id)
    assert stored in (
        {("A", "1"): 45, ("A", "2"): 30, ("B", "1"): 20},
        {("A", "1"): 40, ("A", "2"): 36, ("B", "1"): 20},
    )
    assert audit_count(session_factory, community_id) == 1


def test_updates_give_up_when_the_community_lock_is_held_too_long(
    session_factory: sessionmaker[Session],
) -> None:
    community_id, ids = community_with(session_factory, ["A,1,40"])
    clock = ManualClock(NOW)
    with session_factory() as holder, session_factory() as waiter:
        set_community_context(holder, community_id)
        PostgresCommunityRepository(holder).lock(community_id)  # e.g. a load in progress
        set_community_context(waiter, community_id)
        repositories = (
            PostgresCommunityRepository(waiter, 200),
            PostgresUnitRepository(waiter),
            PostgresRulesRepository(waiter),
            PostgresCoefficientChangeRepository(waiter),
            clock,
        )
        with pytest.raises(LoadInProgress, match="Another operation"):
            UpdateUnitCoefficient(*repositories)(
                community_id, ids[("A", "1")], Decimal(41), ACCOUNT
            )
        waiter.rollback()
        with (
            stage_units(community_id, [HEADER, "A,1,41"], clock) as staged,
            pytest.raises(LoadInProgress),
        ):
            UpdateCoefficients(*repositories)(community_id, staged, ACCOUNT)
    assert stored_units(session_factory, community_id) == {("A", "1"): 40}
