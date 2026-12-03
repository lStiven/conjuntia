"""(C) A load or a coefficient update and a lowering of the tolerance, at the same instant,
never leave a total above 100 % plus the tolerance.

A tolerance change takes the community row lock (`FOR UPDATE`) before the rules lock, and
loads and updates read the tolerance under that same lock. Each case is built so that both
operations are valid alone and invalid together: the load or update would reach 100.4 under
a tolerance of 0.5, and the lowering to 0.1 is fine for the units as they were.

Each competitor waits after reading **every input of its decision** until the other has done
the same: the load and the update after reading the units and then the tolerance (which they
read last), the lowering after reading the units. Without the community lock both decide
from the old state and both commit, so the test fails whatever the timing; with it the
second one is blocked, the wait times out, and the first commits before the second reads.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from decimal import Decimal
from threading import Barrier, BrokenBarrierError
from uuid import UUID, uuid4

from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_coefficient_change_repository import (
    PostgresCoefficientChangeRepository,
)
from mi_conjunto.communities.adapters.postgres_repository import PostgresCommunityRepository
from mi_conjunto.communities.adapters.postgres_rules_repository import (
    PostgresRuleChangeRepository,
    PostgresRulesRepository,
)
from mi_conjunto.communities.adapters.postgres_unit_repository import PostgresUnitRepository
from mi_conjunto.communities.application.change_rules import ChangeRules, ToleranceBelowTotal
from mi_conjunto.communities.application.load_units import (
    LoadUnits,
    TotalAboveLimit,
    stage_units,
)
from mi_conjunto.communities.application.update_coefficients import UpdateUnitCoefficient
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.rules import CommunityRules, RuleName
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .test_coefficient_update_concurrency import (
    READ_OVERLAP_SECONDS,
    OverlappingReads,
    community_with,
)
from .test_unit_isolation import NOW
from .test_units_load_concurrency import HEADER, stored_units

ACCOUNT = UUID("00000000-0000-4000-8000-0000000000aa")

Operation = Callable[[Session, Barrier], object]


class PausedAfterToleranceRead(PostgresRulesRepository):
    """The load and the update read the tolerance last, after the units: holding them here
    until the lowering has read the units too means both decide from the old state, with
    every input read. Without that, the lowering could commit before the load reads the
    tolerance, and the load would be rejected with no lock involved."""

    def __init__(self, session: Session, read: Barrier) -> None:
        super().__init__(session)
        self._read = read

    def get(self, community_id: CommunityId) -> CommunityRules:
        rules = super().get(community_id)
        with suppress(BrokenBarrierError):  # broken when the lock holds the other one back
            self._read.wait(timeout=READ_OVERLAP_SECONDS)
        return rules


def set_tolerance(
    session_factory: sessionmaker[Session], community_id: CommunityId, value: str
) -> None:
    with session_factory() as session:
        set_community_context(session, community_id)
        ChangeRules(
            PostgresCommunityRepository(session),
            PostgresUnitRepository(session),
            PostgresRulesRepository(session),
            PostgresRuleChangeRepository(session),
            ManualClock(NOW),
            uuid4,
        )(community_id, {RuleName.COEFFICIENT_TOLERANCE: Decimal(value)}, ACCOUNT)
        session.commit()


def lower_tolerance(community_id: CommunityId, value: str) -> Operation:
    def run(session: Session, read: Barrier) -> object:
        return ChangeRules(
            PostgresCommunityRepository(session),
            OverlappingReads(session, read),
            PostgresRulesRepository(session),
            PostgresRuleChangeRepository(session),
            ManualClock(NOW),
            uuid4,
        )(community_id, {RuleName.COEFFICIENT_TOLERANCE: Decimal(value)}, ACCOUNT)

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
            except (TotalAboveLimit, ToleranceBelowTotal):  # the only expected rejections
                session.rollback()
                return "rejected"
            session.commit()
            return "accepted"

    with ThreadPoolExecutor(max_workers=len(operations)) as pool:
        return list(pool.map(run, operations))


def tolerance_in_force(
    session_factory: sessionmaker[Session], community_id: CommunityId
) -> Decimal:
    with session_factory() as session:
        set_community_context(session, community_id)
        return PostgresRulesRepository(session).get(community_id).coefficient_tolerance


def test_a_load_and_a_lowering_of_the_tolerance_never_leave_a_total_above_the_cap(
    session_factory: sessionmaker[Session],
) -> None:
    community_id, _ = community_with(session_factory, ["A,1,60"])  # total 60
    set_tolerance(session_factory, community_id, "0.5")
    clock = ManualClock(NOW)
    # Staged before the race, so both competitors reach the database at the same moment.
    with stage_units(community_id, [HEADER, "B,1,40.4"], clock) as staged:

        def load(session: Session, read: Barrier) -> object:
            return LoadUnits(
                PostgresCommunityRepository(session),
                PostgresUnitRepository(session),
                PausedAfterToleranceRead(session, read),
                clock,
            )(community_id, staged)

        outcomes = race(session_factory, community_id, [load, lower_tolerance(community_id, "0.1")])

    assert sorted(outcomes) == ["accepted", "rejected"]
    total = sum(stored_units(session_factory, community_id).values())
    tolerance = tolerance_in_force(session_factory, community_id)
    assert total <= 100 + tolerance
    if outcomes[0] == "accepted":  # the load won (100.4): the tolerance had to stay at 0.5
        assert (total, tolerance) == (Decimal("100.4"), Decimal("0.5"))
    else:  # the lowering won: the load (100.4) no longer fits under 0.1
        assert (total, tolerance) == (Decimal(60), Decimal("0.1"))


def test_a_coefficient_update_and_a_lowering_of_the_tolerance_never_leave_a_total_above_the_cap(
    session_factory: sessionmaker[Session],
) -> None:
    community_id, ids = community_with(session_factory, ["A,1,60", "A,2,40"])  # total 100
    set_tolerance(session_factory, community_id, "0.5")

    def update(session: Session, read: Barrier) -> object:
        return UpdateUnitCoefficient(
            PostgresCommunityRepository(session),
            PostgresUnitRepository(session),
            PausedAfterToleranceRead(session, read),
            PostgresCoefficientChangeRepository(session),
            ManualClock(NOW),
            uuid4,
        )(community_id, ids[("A", "1")], Decimal("60.4"), ACCOUNT)

    outcomes = race(session_factory, community_id, [update, lower_tolerance(community_id, "0.1")])

    assert sorted(outcomes) == ["accepted", "rejected"]
    stored = stored_units(session_factory, community_id)
    tolerance = tolerance_in_force(session_factory, community_id)
    assert sum(stored.values()) <= 100 + tolerance
    if outcomes[0] == "accepted":  # the update won (100.4): the tolerance had to stay at 0.5
        assert (stored[("A", "1")], tolerance) == (Decimal("60.4"), Decimal("0.5"))
    else:  # the lowering won: the update no longer fits under 0.1
        assert (stored[("A", "1")], tolerance) == (Decimal(60), Decimal("0.1"))
