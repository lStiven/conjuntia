"""Configurable rules: ranges, types, notice and the audit record (rule 16).

The defaults and the rejections through the API are in tests/communities/integration.
"""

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
)

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
COMMUNITY = CommunityId(UUID("00000000-0000-4000-8000-000000000001"))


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
