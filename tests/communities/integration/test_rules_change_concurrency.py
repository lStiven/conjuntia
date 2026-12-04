"""Simultaneous changes to a community's rules are applied one after the other.

`ChangeRules` locks the rules row (`FOR UPDATE`, after inserting the defaults when the
community has none) before reading it, so each audit record's previous value is the value
really in force: the audit is a chain, never two records from the same starting value.

Each competitor waits after reading the rules until the other has read them too. Without
the lock both read the same value and both audit from it, so the test fails; with it the
second one is blocked in `lock`, the wait times out, and the first one commits first.

The last test races a tolerance change against any other rule: every change takes the
community row before the rules row, so the two can never wait for each other.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import datetime, timedelta
from decimal import Decimal
from threading import Barrier, BrokenBarrierError
from typing import Final
from uuid import UUID, uuid4

import pytest
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_repository import PostgresCommunityRepository
from mi_conjunto.communities.adapters.postgres_rules_repository import (
    PostgresRuleChangeRepository,
    PostgresRulesRepository,
)
from mi_conjunto.communities.adapters.postgres_unit_repository import PostgresUnitRepository
from mi_conjunto.communities.application.change_rules import ChangeRules, RulesChangeInProgress
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.rules import CommunityRules, RuleName, RuleValue
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .test_unit_isolation import NOW, new_community

ACCOUNT = UUID("00000000-0000-4000-8000-0000000000aa")
READ_OVERLAP_SECONDS: Final = 1.0


class OverlappingReads(PostgresRulesRepository):
    """Holds each competitor after it reads the rules until all have read."""

    def __init__(self, session: Session, read: Barrier) -> None:
        super().__init__(session)
        self._read = read

    def lock(self, community_id: CommunityId) -> CommunityRules:
        rules = super().lock(community_id)
        with suppress(BrokenBarrierError):
            self._read.wait(timeout=READ_OVERLAP_SECONDS)
        return rules


def change(
    session_factory: sessionmaker[Session],
    community_id: CommunityId,
    values: list[int],
    at: datetime = NOW,
) -> None:
    start, read = Barrier(len(values)), Barrier(len(values))

    def run(days: int) -> None:
        with session_factory() as session:  # own connection per competitor
            set_community_context(session, community_id)
            start.wait()
            ChangeRules(
                PostgresCommunityRepository(session),
                PostgresUnitRepository(session),
                OverlappingReads(session, read),
                PostgresRuleChangeRepository(session),
                ManualClock(at),
                uuid4,
            )(community_id, {RuleName.MIN_NOTICE_DAYS: days}, ACCOUNT)
            session.commit()

    with ThreadPoolExecutor(max_workers=len(values)) as pool:
        list(pool.map(run, values))


def audit_chain(
    session_factory: sessionmaker[Session], community_id: CommunityId
) -> tuple[int, list[tuple[str, str]]]:
    with session_factory() as session:
        set_community_context(session, community_id)
        rules = PostgresRulesRepository(session).get(community_id)
        audit = PostgresRuleChangeRepository(session).list(community_id)
    return rules.min_notice_days, [(c.previous, c.new) for c in audit]


@pytest.mark.parametrize("first_change", [True, False])
def test_two_changes_at_once_are_audited_as_a_chain(
    session_factory: sessionmaker[Session], first_change: bool
) -> None:
    community_id = new_community(session_factory, "900123456-8")
    if not first_change:  # the rules row exists already
        # An hour earlier, so the audit (newest first) lists it last.
        change(session_factory, community_id, [16], NOW - timedelta(hours=1))
    start = "15" if first_change else "16"

    change(session_factory, community_id, [20, 30])

    in_force, audit = audit_chain(session_factory, community_id)
    if not first_change:
        assert audit[-1] == ("15", "16")
    pairs = set(audit if first_change else audit[:-1])
    assert len(pairs) == 2
    # One went first from the starting value; the other started from the first one's value.
    assert pairs in ({(start, "20"), ("20", "30")}, {(start, "30"), ("30", "20")})
    last = next(new for previous, new in pairs if previous != start)
    assert in_force == int(last)


@pytest.mark.parametrize("row_exists", [False, True])
def test_a_change_gives_up_when_the_rules_lock_is_held_too_long(
    session_factory: sessionmaker[Session], row_exists: bool
) -> None:
    """Without a row the wait is on the holder's uncommitted insert; with one, on FOR UPDATE."""
    community_id = new_community(session_factory, "900123456-8")
    if row_exists:
        change(session_factory, community_id, [16])
    with session_factory() as holder, session_factory() as waiter:
        set_community_context(holder, community_id)
        PostgresRulesRepository(holder).lock(community_id)
        set_community_context(waiter, community_id)
        with pytest.raises(RulesChangeInProgress, match="Another change"):
            ChangeRules(
                PostgresCommunityRepository(waiter),
                PostgresUnitRepository(waiter),
                PostgresRulesRepository(waiter, 200),
                PostgresRuleChangeRepository(waiter),
                ManualClock(NOW),
            )(community_id, {RuleName.MIN_NOTICE_DAYS: 20}, ACCOUNT)
    expected = (16, [("15", "16")]) if row_exists else (15, [])
    assert audit_chain(session_factory, community_id) == expected


@pytest.mark.parametrize("row_exists", [False, True])
def test_a_tolerance_change_and_another_rule_at_once_never_deadlock(
    session_factory: sessionmaker[Session], row_exists: bool
) -> None:
    """Every change takes the community row first and the rules row second. If the tolerance
    change held the community and waited for the rules row while the other change held the
    rules row and waited, through its audit row's foreign key, for the community, PostgreSQL
    would abort one with a deadlock (after 1 s, before any `lock_timeout`)."""
    community_id = new_community(session_factory, "900123456-8")
    if row_exists:
        change(session_factory, community_id, [16], NOW - timedelta(hours=1))
    changes: list[dict[RuleName, RuleValue]] = [
        {RuleName.MIN_NOTICE_DAYS: 20},
        {RuleName.COEFFICIENT_TOLERANCE: Decimal("0.500")},
    ]
    start, read = Barrier(len(changes)), Barrier(len(changes))

    def run(values: dict[RuleName, RuleValue]) -> None:
        with session_factory() as session:  # own connection per competitor
            set_community_context(session, community_id)
            start.wait()
            ChangeRules(
                PostgresCommunityRepository(session),
                PostgresUnitRepository(session),
                OverlappingReads(session, read),
                PostgresRuleChangeRepository(session),
                ManualClock(NOW),
                uuid4,
            )(community_id, values, ACCOUNT)
            session.commit()

    with ThreadPoolExecutor(max_workers=len(changes)) as pool:
        list(pool.map(run, changes))  # re-raises a deadlock, a timeout or anything else

    with session_factory() as session:
        set_community_context(session, community_id)
        rules = PostgresRulesRepository(session).get(community_id)
        audit = PostgresRuleChangeRepository(session).list(community_id)
    assert (rules.min_notice_days, rules.coefficient_tolerance) == (20, Decimal("0.500"))
    expected = {("15", "16"), ("15", "20"), ("16", "20"), ("0.050", "0.500")}
    assert {(c.previous, c.new) for c in audit} <= expected
    assert len(audit) == (3 if row_exists else 2)
    assert {c.rule for c in audit} >= {RuleName.MIN_NOTICE_DAYS, RuleName.COEFFICIENT_TOLERANCE}
