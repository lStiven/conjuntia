"""Changing a community's rules, with fake repositories and a manual clock."""

from __future__ import annotations

from collections.abc import Collection
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from tests.communities.unit.fakes import FakeCommunities

from mi_conjunto.communities.application.change_rules import (
    ChangeRules,
    RulesChangeInProgress,
    RulesChangeReport,
    ToleranceBelowTotal,
)
from mi_conjunto.communities.application.load_units import CommunityNotFound
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.rules import (
    CommunityRules,
    InvalidRules,
    LotteryFrequency,
    RuleChange,
    RuleName,
    RuleValue,
)
from mi_conjunto.communities.domain.unit import Unit, UnitId
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
COMMUNITY = CommunityId(UUID("00000000-0000-4000-8000-000000000001"))
ACCOUNT = UUID("00000000-0000-4000-8000-0000000000aa")


class FakeUnits:
    def __init__(self, *coefficients: str) -> None:
        self.coefficients_list = [Decimal(c) for c in coefficients]
        self.read = False

    def add(self, unit: Unit) -> bool:
        raise AssertionError("a rules change never adds units")

    def coefficients_by_key(self, community_id: CommunityId) -> dict[tuple[str, str], Decimal]:
        self.read = True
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
        self.order: list[str] = []

    def get(self, community_id: CommunityId) -> CommunityRules:
        return self.stored or CommunityRules()

    def lock(self, community_id: CommunityId) -> CommunityRules:
        self.locked = True
        self.order.append("rules")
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
    known: bool = True,
    units: FakeUnits | None = None,
    communities: FakeCommunities | None = None,
) -> ChangeRules:
    return ChangeRules(
        communities or FakeCommunities(known),
        units or FakeUnits(),
        rules,
        changes,
        ManualClock(NOW),
        uuid4,
    )


def test_each_changed_rule_is_saved_and_audited() -> None:
    rules, changes = FakeRules(), FakeChanges()
    report = use_case(rules, changes)(
        COMMUNITY,
        {
            RuleName.MAX_PROXIES_PER_PERSON: 3,
            RuleName.LOTTERY_FREQUENCY: LotteryFrequency.SEMIANNUAL,
        },
        ACCOUNT,
    )
    expected = CommunityRules(
        max_proxies_per_person=3, lottery_frequency=LotteryFrequency.SEMIANNUAL
    )
    assert report == RulesChangeReport(
        expected, (RuleName.MAX_PROXIES_PER_PERSON, RuleName.LOTTERY_FREQUENCY)
    )
    assert rules.stored == expected
    audit = [(c.rule, c.previous, c.new, c.changed_by, c.changed_at) for c in changes.added]
    assert audit == [
        (RuleName.MAX_PROXIES_PER_PERSON, "2", "3", ACCOUNT, NOW),
        (RuleName.LOTTERY_FREQUENCY, "yearly", "semiannual", ACCOUNT, NOW),
    ]
    assert all(c.community_id == COMMUNITY for c in changes.added)


def test_the_previous_value_is_the_one_in_force_not_the_default() -> None:
    rules, changes = FakeRules(CommunityRules(min_notice_days=30)), FakeChanges()
    use_case(rules, changes)(COMMUNITY, {RuleName.MIN_NOTICE_DAYS: 20}, ACCOUNT)
    assert [(c.previous, c.new) for c in changes.added] == [("30", "20")]


def test_a_rule_sent_with_its_current_value_is_not_audited() -> None:
    rules, changes = FakeRules(CommunityRules(max_proxies_per_person=3)), FakeChanges()
    report = use_case(rules, changes)(
        COMMUNITY,
        {RuleName.MAX_PROXIES_PER_PERSON: 3, RuleName.TENANT_MAY_ENTER_LOTTERY: True},
        ACCOUNT,
    )
    assert report.changed == (RuleName.TENANT_MAY_ENTER_LOTTERY,)
    assert [c.rule for c in changes.added] == [RuleName.TENANT_MAY_ENTER_LOTTERY]


def test_nothing_changed_writes_nothing_not_even_the_row() -> None:
    rules, changes = FakeRules(), FakeChanges()
    report = use_case(rules, changes)(COMMUNITY, {RuleName.MIN_NOTICE_DAYS: 15}, ACCOUNT)
    assert report == RulesChangeReport(CommunityRules(), ())
    assert not rules.locked and rules.stored is None
    assert changes.added == []


class ChangedMeanwhile(FakeRules):
    """Another change committed the same value between the unlocked read and the lock."""

    def get(self, community_id: CommunityId) -> CommunityRules:
        return CommunityRules()


def test_a_change_already_made_by_someone_else_is_not_audited_twice() -> None:
    rules, changes = ChangedMeanwhile(CommunityRules(min_notice_days=20)), FakeChanges()
    report = use_case(rules, changes)(COMMUNITY, {RuleName.MIN_NOTICE_DAYS: 20}, ACCOUNT)
    assert report == RulesChangeReport(CommunityRules(min_notice_days=20), ())
    assert rules.locked and changes.added == []


def test_one_invalid_value_rejects_every_change_before_the_lock() -> None:
    rules, changes = FakeRules(), FakeChanges()
    with pytest.raises(InvalidRules, match="max_people_per_tenant must be between 0 and 4"):
        use_case(rules, changes)(
            COMMUNITY,
            {RuleName.MAX_PROXIES_PER_PERSON: 3, RuleName.MAX_PEOPLE_PER_TENANT: 5},
            ACCOUNT,
        )
    assert not rules.locked
    assert rules.stored is None and changes.added == []


def test_an_empty_change_is_rejected() -> None:
    with pytest.raises(InvalidRules, match="at least one rule"):
        use_case(FakeRules(), FakeChanges())(COMMUNITY, {}, ACCOUNT)


def test_an_unknown_community_is_not_found() -> None:
    rules = FakeRules()
    with pytest.raises(CommunityNotFound):
        use_case(rules, FakeChanges(), known=False)(
            COMMUNITY, {RuleName.MIN_NOTICE_DAYS: 20}, ACCOUNT
        )
    assert not rules.locked


# The coefficient tolerance


def test_the_default_tolerance_is_five_hundredths_of_a_percent() -> None:
    assert CommunityRules().coefficient_tolerance == Decimal("0.05")


def test_a_tolerance_change_is_saved_and_audited_as_plain_text_with_three_decimals() -> None:
    rules, changes = FakeRules(), FakeChanges()
    report = use_case(rules, changes)(
        COMMUNITY, {RuleName.COEFFICIENT_TOLERANCE: Decimal("0.1")}, ACCOUNT
    )
    assert report.changed == (RuleName.COEFFICIENT_TOLERANCE,)
    assert rules.stored == CommunityRules(coefficient_tolerance=Decimal("0.100"))
    assert [(c.rule, c.previous, c.new) for c in changes.added] == [
        (RuleName.COEFFICIENT_TOLERANCE, "0.050", "0.100")
    ]


def test_the_same_tolerance_with_other_trailing_zeros_is_no_change() -> None:
    rules, changes = FakeRules(), FakeChanges()
    report = use_case(rules, changes)(
        COMMUNITY, {RuleName.COEFFICIENT_TOLERANCE: Decimal("0.05000")}, ACCOUNT
    )
    assert report.changed == ()
    assert changes.added == [] and not rules.locked


@pytest.mark.parametrize("value", ["-0.001", "1.001", "2", "0.0001", "NaN", "Infinity"])
def test_a_tolerance_out_of_range_or_with_too_many_decimals_is_rejected_before_any_lock(
    value: str,
) -> None:
    rules, changes, communities = FakeRules(), FakeChanges(), FakeCommunities()
    with pytest.raises(InvalidRules, match="coefficient_tolerance"):
        use_case(rules, changes, communities=communities)(
            COMMUNITY, {RuleName.COEFFICIENT_TOLERANCE: Decimal(value)}, ACCOUNT
        )
    assert not rules.locked and not communities.locked


@pytest.mark.parametrize("value", [0.05, 1, True, "0.05"])
def test_a_tolerance_that_is_not_a_decimal_is_rejected(value: object) -> None:
    with pytest.raises(InvalidRules, match="must be a decimal number"):
        use_case(FakeRules(), FakeChanges())(
            COMMUNITY,
            {RuleName.COEFFICIENT_TOLERANCE: value},  # type: ignore[dict-item]  # a wrong type on purpose
            ACCOUNT,
        )


def test_the_edges_of_the_range_are_accepted() -> None:
    for value in ("0", "1", "1.000", "0.001"):
        rules = FakeRules()
        use_case(rules, FakeChanges())(
            COMMUNITY, {RuleName.COEFFICIENT_TOLERANCE: Decimal(value)}, ACCOUNT
        )
        assert rules.stored is not None
        assert rules.stored.coefficient_tolerance == Decimal(value)


@pytest.mark.parametrize(
    "values",
    [{RuleName.COEFFICIENT_TOLERANCE: Decimal("0.5")}, {RuleName.MIN_NOTICE_DAYS: 20}],
)
def test_every_change_takes_the_community_lock_before_the_rules_lock(
    values: dict[RuleName, RuleValue],
) -> None:
    """One lock order for all changes, or a tolerance change and another rule deadlock."""
    order: list[str] = []
    communities, rules = FakeCommunities(order=order), FakeRules()
    rules.order = order
    use_case(rules, FakeChanges(), communities=communities)(COMMUNITY, values, ACCOUNT)
    assert order == ["community", "rules"]


def test_a_community_row_held_too_long_is_a_rules_change_in_progress_and_changes_nothing() -> None:
    rules, changes = FakeRules(), FakeChanges()
    with pytest.raises(RulesChangeInProgress, match="Another change to this community's rules"):
        use_case(rules, changes, communities=FakeCommunities(busy=True))(
            COMMUNITY, {RuleName.MIN_NOTICE_DAYS: 20}, ACCOUNT
        )
    assert not rules.locked and rules.stored is None and changes.added == []


def test_lowering_the_tolerance_below_the_total_is_rejected_and_changes_nothing() -> None:
    rules, changes = FakeRules(CommunityRules(coefficient_tolerance=Decimal("0.2"))), FakeChanges()
    units = FakeUnits("60", "40.1")
    with pytest.raises(ToleranceBelowTotal) as raised:
        use_case(rules, changes, units=units)(
            COMMUNITY, {RuleName.COEFFICIENT_TOLERANCE: Decimal("0.05")}, ACCOUNT
        )
    assert raised.value.total == Decimal("100.1")
    assert raised.value.limit == Decimal("100.05")
    assert "100.100000" in str(raised.value) and "100.050" in str(raised.value)
    assert rules.stored == CommunityRules(coefficient_tolerance=Decimal("0.2"))
    assert changes.added == []


def test_lowering_the_tolerance_down_to_exactly_the_total_is_accepted() -> None:
    rules, changes = FakeRules(CommunityRules(coefficient_tolerance=Decimal("0.2"))), FakeChanges()
    units = FakeUnits("60", "40.1")
    use_case(rules, changes, units=units)(
        COMMUNITY, {RuleName.COEFFICIENT_TOLERANCE: Decimal("0.1")}, ACCOUNT
    )
    assert [(c.previous, c.new) for c in changes.added] == [("0.200", "0.100")]


def test_raising_the_tolerance_never_looks_at_the_units() -> None:
    units = FakeUnits("60", "50")  # already above any tolerance: nothing to check on a raise
    use_case(FakeRules(), FakeChanges(), units=units)(
        COMMUNITY, {RuleName.COEFFICIENT_TOLERANCE: Decimal("1")}, ACCOUNT
    )
    assert not units.read


def test_a_total_below_100_never_blocks_lowering_the_tolerance_to_zero() -> None:
    rules = FakeRules()
    use_case(rules, FakeChanges(), units=FakeUnits("30", "20"))(
        COMMUNITY, {RuleName.COEFFICIENT_TOLERANCE: Decimal(0)}, ACCOUNT
    )
    assert rules.stored is not None and rules.stored.coefficient_tolerance == 0


def test_an_unknown_community_is_not_found_before_the_tolerance_lock() -> None:
    communities = FakeCommunities(known=False)
    with pytest.raises(CommunityNotFound):
        use_case(FakeRules(), FakeChanges(), communities=communities)(
            COMMUNITY, {RuleName.COEFFICIENT_TOLERANCE: Decimal("0.5")}, ACCOUNT
        )
    assert not communities.locked
