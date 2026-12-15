"""Changing a community's rules, with fake repositories and a manual clock.

What the API and PostgreSQL show (audit, lock order, tolerance against the total) is in
tests/communities/integration; here only what a request cannot set up.
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from tests.communities.unit.fakes import FakeCommunities

from mi_conjunto.communities.application.change_rules import (
    ChangeRules,
    RulesChangeReport,
)
from mi_conjunto.communities.application.load_units import CommunityNotFound
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.rules import (
    CommunityRules,
    InvalidRules,
    RuleChange,
    RuleName,
)
from mi_conjunto.communities.domain.unit import Unit, UnitId
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
COMMUNITY = CommunityId(UUID("00000000-0000-4000-8000-000000000001"))
ACCOUNT = UUID("00000000-0000-4000-8000-0000000000aa")


class FakeUnits:
    def __init__(self, *coefficients: str) -> None:
        self.coefficients_list = [Decimal(c) for c in coefficients]

    def add(self, unit: Unit) -> bool:
        raise AssertionError("a rules change never adds units")

    def coefficients_by_key(self, community_id: CommunityId) -> dict[tuple[str, str], Decimal]:
        return {("A", str(i)): c for i, c in enumerate(self.coefficients_list)}

    def coefficients(
        self, community_id: CommunityId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, Decimal]:
        raise AssertionError("a rules change reads the totals only")

    def get(self, community_id: CommunityId, unit_id: UnitId) -> Unit | None:
        raise AssertionError("a rules change reads the totals only")

    def list(self, community_id: CommunityId) -> list[Unit]:
        raise AssertionError("a rules change reads the totals only")

    def set_coefficient(
        self, community_id: CommunityId, unit_id: UnitId, coefficient: Decimal
    ) -> None:
        raise AssertionError("a rules change never edits a unit")


class FakeRules:
    def __init__(self, stored: CommunityRules | None = None) -> None:
        self.stored = stored
        self.locked = False

    def get(self, community_id: CommunityId) -> CommunityRules:
        return self.stored or CommunityRules()

    def lock(self, community_id: CommunityId) -> CommunityRules:
        self.locked = True
        if self.stored is None:
            self.stored = CommunityRules()
        return self.stored

    def save(self, community_id: CommunityId, rules: CommunityRules) -> None:
        assert self.locked, "saved without the lock"
        self.stored = rules


class FakeChanges:
    def __init__(self) -> None:
        self.added: list[RuleChange] = []

    def add(self, change: RuleChange) -> None:
        self.added.append(change)

    def list(self, community_id: CommunityId) -> list[RuleChange]:
        return list(reversed(self.added))


def use_case(
    rules: FakeRules,
    changes: FakeChanges,
    communities: FakeCommunities | None = None,
) -> ChangeRules:
    return ChangeRules(
        communities or FakeCommunities(),
        FakeUnits(),
        rules,
        changes,
        ManualClock(NOW),
        uuid4,
    )


class ChangedMeanwhile(FakeRules):
    """Another change committed the same value between the unlocked read and the lock."""

    def get(self, community_id: CommunityId) -> CommunityRules:
        return CommunityRules()


def test_a_change_already_made_by_someone_else_is_not_audited_twice() -> None:
    rules, changes = ChangedMeanwhile(CommunityRules(min_notice_days=20)), FakeChanges()
    report = use_case(rules, changes)(COMMUNITY, {RuleName.MIN_NOTICE_DAYS: 20}, ACCOUNT)
    assert report == RulesChangeReport(CommunityRules(min_notice_days=20), ())
    assert rules.locked and changes.added == []


# The coefficient tolerance


@pytest.mark.parametrize("value", [0.05, 1, True, "0.05"])
def test_a_tolerance_that_is_not_a_decimal_is_rejected(value: object) -> None:
    with pytest.raises(InvalidRules, match="must be a decimal number"):
        use_case(FakeRules(), FakeChanges())(
            COMMUNITY,
            {RuleName.COEFFICIENT_TOLERANCE: value},  # type: ignore[dict-item]  # a wrong type on purpose
            ACCOUNT,
        )


def test_an_unknown_community_is_not_found_before_the_tolerance_lock() -> None:
    communities = FakeCommunities(known=False)
    with pytest.raises(CommunityNotFound):
        use_case(FakeRules(), FakeChanges(), communities=communities)(
            COMMUNITY, {RuleName.COEFFICIENT_TOLERANCE: Decimal("0.5")}, ACCOUNT
        )
    assert not communities.locked
