"""What opening copies and what must hold (`domain/opening.py`), without a database."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from mi_conjunto.assemblies.domain.opening import (
    DEADLINE_MARGIN,
    CoefficientsOutOfTolerance,
    DeadlineNotReached,
    NotTheDay,
    Opening,
    UnitsMismatch,
    good_standing_deadline,
    plan_opening,
    rules_snapshot,
)
from mi_conjunto.communities.api import CommunityRules, LotteryFrequency, UnitId
from mi_conjunto.shared.api import end_of_local_day, local_date, start_of_local_day

SCHEDULED = datetime(2027, 1, 20, 15, tzinfo=UTC)


def _units(*coefficients: str) -> dict[UnitId, Decimal]:
    return {UnitId(uuid4()): Decimal(c) for c in coefficients}


def _open(
    units: dict[UnitId, Decimal],
    *,
    now: datetime = SCHEDULED,
    rules: CommunityRules | None = None,
    confirmed: int | None = None,
    standing: set[UnitId] | None = None,
) -> Opening:
    return plan_opening(
        scheduled_at=SCHEDULED,
        now=now,
        rules=rules or CommunityRules(),
        units_confirmed=len(units) if confirmed is None else confirmed,
        coefficients=units,
        in_good_standing=set(units) if standing is None else standing,
    )


def test_the_deadline_is_the_rules_days_before_the_assembly() -> None:
    assert good_standing_deadline(SCHEDULED, CommunityRules()) == SCHEDULED - timedelta(days=1)
    wider = CommunityRules(outstanding_items_deadline_days=7)
    assert good_standing_deadline(SCHEDULED, wider) == SCHEDULED - timedelta(days=7)


def test_it_cannot_open_at_or_before_the_deadline_but_can_right_after() -> None:
    units = _units("50", "50")
    deadline = good_standing_deadline(SCHEDULED, CommunityRules())
    open_from = deadline + DEADLINE_MARGIN  # a margin, so the answer about the deadline is final

    for now in (deadline - timedelta(hours=1), deadline, open_from):
        with pytest.raises(DeadlineNotReached):
            _open(units, now=now)
    # Just past the deadline is still the day before: only the day itself opens it.
    with pytest.raises(NotTheDay):
        _open(units, now=open_from + timedelta(microseconds=1))


def test_it_opens_only_on_the_scheduled_day_in_colombian_time() -> None:
    units = _units("50", "50")
    first_instant = start_of_local_day(local_date(SCHEDULED))
    end = end_of_local_day(local_date(SCHEDULED))

    assert _open(units, now=first_instant).total == Decimal(100)
    assert _open(units, now=end - timedelta(microseconds=1)).total == Decimal(100)
    with pytest.raises(NotTheDay) as early:
        _open(units, now=first_instant - timedelta(microseconds=1))
    assert early.value.passed is False
    with pytest.raises(NotTheDay) as late:
        _open(units, now=end)
    assert late.value.passed is True


def test_the_units_confirmed_must_match_the_units_loaded() -> None:
    with pytest.raises(UnitsMismatch) as mismatch:
        _open(_units("50", "50"), confirmed=3)
    assert (mismatch.value.confirmed, mismatch.value.loaded) == (3, 2)


def test_the_total_must_be_within_the_tolerance_of_one_hundred() -> None:
    rules = CommunityRules()  # tolerance 0.050
    assert _open(_units("50", "50.05"), rules=rules).total == Decimal("100.05")
    assert _open(_units("50", "49.95"), rules=rules).total == Decimal("99.95")
    for total in ("50.051", "49.949"):
        with pytest.raises(CoefficientsOutOfTolerance) as refused:
            _open(_units("50", total), rules=rules)
        assert refused.value.tolerance == Decimal("0.050")


def test_a_community_without_units_cannot_open() -> None:
    with pytest.raises(CoefficientsOutOfTolerance):
        _open({})


def test_who_may_vote_follows_good_standing_and_the_rule() -> None:
    units = _units("50", "50")
    owing, clean = list(units)

    strict = _open(units, standing={clean})
    lenient = _open(
        units, standing={clean}, rules=CommunityRules(unit_with_outstanding_items_may_vote=True)
    )

    assert {copy.unit_id: copy.may_vote for copy in strict.units} == {owing: False, clean: True}
    assert all(copy.may_vote for copy in lenient.units)
    assert {copy.unit_id: copy.coefficient for copy in strict.units} == units


def test_the_rules_are_copied_as_plain_values() -> None:
    snapshot = rules_snapshot(
        CommunityRules(lottery_frequency=LotteryFrequency.QUARTERLY, max_proxies_per_person=3)
    )

    assert snapshot["max_proxies_per_person"] == 3
    assert snapshot["lottery_frequency"] == "quarterly"
    assert snapshot["coefficient_tolerance"] == "0.050"
    assert snapshot["unit_with_outstanding_items_may_vote"] is False
    assert snapshot["outstanding_items_deadline_days"] == 1
