"""Configurable rules: defaults, ranges, types and the audit record (rule 16)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.rules import (
    CommunityRules,
    InvalidRules,
    LotteryFrequency,
    NoticeTooShort,
    RuleChange,
    RuleChangeId,
    RuleName,
    RuleValue,
    check_notice_period,
    rule_text,
)

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
COMMUNITY = CommunityId(UUID("00000000-0000-4000-8000-000000000001"))


def test_the_defaults_are_the_approved_ones() -> None:
    rules = CommunityRules()
    assert rules.unit_with_outstanding_items_may_vote is False
    assert rules.max_proxies_per_person == 2
    assert rules.min_notice_days == 15
    assert rules.temporary_pass_days == 1
    assert rules.tenant_may_enter_lottery is False
    assert rules.max_people_per_tenant == 4
    assert rules.max_tenants_per_unit == 2
    assert rules.lottery_frequency is LotteryFrequency.YEARLY
    assert rules.max_active_visitor_qr_per_unit == 10
    assert rules.max_active_passes_per_unit == 3
    assert rules.outstanding_items_deadline_days == 1  # the day before the assembly
    assert rules.assembly_entry_limit_minutes == 0  # no limit


@pytest.mark.parametrize(
    ("rule", "low", "high"),
    [
        (RuleName.MAX_PROXIES_PER_PERSON, 0, 5),
        (RuleName.MIN_NOTICE_DAYS, 15, 60),
        (RuleName.TEMPORARY_PASS_DAYS, 1, 2),
        (RuleName.MAX_PEOPLE_PER_TENANT, 0, 4),
        (RuleName.MAX_TENANTS_PER_UNIT, 1, 6),
        (RuleName.MAX_ACTIVE_VISITOR_QR_PER_UNIT, 1, 50),
        (RuleName.MAX_ACTIVE_PASSES_PER_UNIT, 1, 10),
        (RuleName.OUTSTANDING_ITEMS_DEADLINE_DAYS, 1, 30),
        (RuleName.ASSEMBLY_ENTRY_LIMIT_MINUTES, 0, 1440),
    ],
)
def test_numeric_rules_accept_their_bounds_and_nothing_beyond(
    rule: RuleName, low: int, high: int
) -> None:
    defaults = CommunityRules()
    assert defaults.with_values({rule: low}).value(rule) == low
    assert defaults.with_values({rule: high}).value(rule) == high
    for outside in (low - 1, high + 1):
        with pytest.raises(InvalidRules, match=f"{rule} must be between {low} and {high}"):
            defaults.with_values({rule: outside})


@pytest.mark.parametrize(
    ("rule", "value", "message"),
    [
        (RuleName.MAX_PROXIES_PER_PERSON, True, "whole number"),
        (RuleName.MIN_NOTICE_DAYS, LotteryFrequency.YEARLY, "whole number"),
        (RuleName.TENANT_MAY_ENTER_LOTTERY, 1, "true or false"),
        (RuleName.UNIT_WITH_OUTSTANDING_ITEMS_MAY_VOTE, 0, "true or false"),
        (RuleName.LOTTERY_FREQUENCY, 12, "quarterly, semiannual, yearly"),
    ],
)
def test_a_value_of_the_wrong_type_is_rejected(
    rule: RuleName, value: RuleValue, message: str
) -> None:
    with pytest.raises(InvalidRules, match=message):
        CommunityRules().with_values({rule: value})


def test_every_frequency_is_allowed() -> None:
    for frequency in LotteryFrequency:
        rules = CommunityRules().with_values({RuleName.LOTTERY_FREQUENCY: frequency})
        assert rules.lottery_frequency is frequency
    assert {f.value for f in LotteryFrequency} == {"quarterly", "semiannual", "yearly"}


def test_with_values_changes_only_what_is_sent() -> None:
    rules = CommunityRules().with_values(
        {RuleName.MAX_PROXIES_PER_PERSON: 3, RuleName.TENANT_MAY_ENTER_LOTTERY: True}
    )
    assert rules == CommunityRules(max_proxies_per_person=3, tenant_may_enter_lottery=True)


def test_direct_construction_is_validated_too() -> None:
    with pytest.raises(InvalidRules):
        CommunityRules(min_notice_days=10)


def test_differences_list_each_changed_rule_with_both_values() -> None:
    before = CommunityRules()
    after = before.with_values(
        {RuleName.MIN_NOTICE_DAYS: 20, RuleName.LOTTERY_FREQUENCY: LotteryFrequency.QUARTERLY}
    )
    assert before.differences(after) == [
        (RuleName.MIN_NOTICE_DAYS, 15, 20),
        (RuleName.LOTTERY_FREQUENCY, LotteryFrequency.YEARLY, LotteryFrequency.QUARTERLY),
    ]
    assert before.differences(before) == []


@pytest.mark.parametrize(
    ("value", "text"),
    [(True, "true"), (False, "false"), (3, "3"), (LotteryFrequency.SEMIANNUAL, "semiannual")],
)
def test_rule_text(value: RuleValue, text: str) -> None:
    assert rule_text(value) == text


def change(previous: str = "2", new: str = "3", at: datetime = NOW) -> RuleChange:
    return RuleChange(
        RuleChangeId(uuid4()),
        COMMUNITY,
        RuleName.MAX_PROXIES_PER_PERSON,
        previous,
        new,
        uuid4(),
        at,
    )


def test_a_rule_change_needs_a_different_value_and_utc() -> None:
    assert change().new == "3"
    with pytest.raises(InvalidRules, match="unchanged"):
        change("2", "2")
    with pytest.raises(InvalidRules, match="UTC"):
        change(at=NOW.astimezone(timezone(timedelta(hours=-5))))


def test_an_event_needs_the_minimum_days_of_notice() -> None:
    now = datetime(2026, 12, 9, 15, tzinfo=UTC)
    rules = CommunityRules(min_notice_days=15)

    check_notice_period(now, now + timedelta(days=15), rules)  # exactly 15 days: allowed
    with pytest.raises(NoticeTooShort) as short:
        check_notice_period(now, now + timedelta(days=15) - timedelta(seconds=1), rules)
    assert short.value.min_days == 15
