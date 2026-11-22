"""The configurable rules of a community, their defaults and ranges, and their audit (rule 16).

Reservation rules are not here: each common area has its own (approved 2026-11-22, they
belong to `reservations`). Changing a rule never rewrites the past: this module only
answers the current value, and the module that owns an event copies the rules when it
opens it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final, NewType
from uuid import UUID

from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.shared.api import DomainError

RuleChangeId = NewType("RuleChangeId", UUID)


class InvalidRules(DomainError):
    """A rule value outside its range or of the wrong type."""


class LotteryFrequency(StrEnum):
    QUARTERLY = "quarterly"
    SEMIANNUAL = "semiannual"
    YEARLY = "yearly"


class RuleName(StrEnum):
    """Each name is also the field of `CommunityRules`, the column and the API key."""

    UNIT_WITH_OUTSTANDING_ITEMS_MAY_VOTE = "unit_with_outstanding_items_may_vote"
    MAX_PROXIES_PER_PERSON = "max_proxies_per_person"
    MIN_NOTICE_DAYS = "min_notice_days"
    TEMPORARY_PASS_DAYS = "temporary_pass_days"
    TENANT_MAY_ENTER_LOTTERY = "tenant_may_enter_lottery"
    MAX_PEOPLE_PER_TENANT = "max_people_per_tenant"
    LOTTERY_FREQUENCY = "lottery_frequency"


# Inclusive ranges of the numeric rules (approved 2026-11-22). The database repeats them.
INT_RANGES: Final[dict[RuleName, tuple[int, int]]] = {
    RuleName.MAX_PROXIES_PER_PERSON: (0, 5),
    RuleName.MIN_NOTICE_DAYS: (15, 60),
    RuleName.TEMPORARY_PASS_DAYS: (1, 2),
    RuleName.MAX_PEOPLE_PER_TENANT: (0, 4),
}
BOOL_RULES: Final = frozenset(
    {RuleName.UNIT_WITH_OUTSTANDING_ITEMS_MAY_VOTE, RuleName.TENANT_MAY_ENTER_LOTTERY}
)

RuleValue = bool | int | LotteryFrequency


@dataclass(frozen=True, slots=True)
class CommunityRules:
    """The rules in force for one community. The field defaults are the product defaults."""

    unit_with_outstanding_items_may_vote: bool = False
    max_proxies_per_person: int = 2
    min_notice_days: int = 15
    temporary_pass_days: int = 1
    tenant_may_enter_lottery: bool = False
    max_people_per_tenant: int = 4
    lottery_frequency: LotteryFrequency = LotteryFrequency.YEARLY

    def __post_init__(self) -> None:
        for name in RuleName:
            value = getattr(self, name)
            if name in BOOL_RULES:
                _as_bool(name, value)
            elif name in INT_RANGES:
                low, high = INT_RANGES[name]
                if not low <= _as_int(name, value) <= high:
                    raise InvalidRules(f"{name} must be between {low} and {high}")
            else:
                _as_frequency(value)

    def value(self, name: RuleName) -> RuleValue:
        value: RuleValue = getattr(self, name)
        return value

    def with_values(self, values: Mapping[RuleName, RuleValue]) -> CommunityRules:
        """A copy with some rules changed. Raises `InvalidRules` for a wrong type or range."""

        def pick(name: RuleName) -> RuleValue:
            return values.get(name, self.value(name))

        return CommunityRules(
            unit_with_outstanding_items_may_vote=_as_bool(
                RuleName.UNIT_WITH_OUTSTANDING_ITEMS_MAY_VOTE,
                pick(RuleName.UNIT_WITH_OUTSTANDING_ITEMS_MAY_VOTE),
            ),
            max_proxies_per_person=_as_int(
                RuleName.MAX_PROXIES_PER_PERSON, pick(RuleName.MAX_PROXIES_PER_PERSON)
            ),
            min_notice_days=_as_int(RuleName.MIN_NOTICE_DAYS, pick(RuleName.MIN_NOTICE_DAYS)),
            temporary_pass_days=_as_int(
                RuleName.TEMPORARY_PASS_DAYS, pick(RuleName.TEMPORARY_PASS_DAYS)
            ),
            tenant_may_enter_lottery=_as_bool(
                RuleName.TENANT_MAY_ENTER_LOTTERY, pick(RuleName.TENANT_MAY_ENTER_LOTTERY)
            ),
            max_people_per_tenant=_as_int(
                RuleName.MAX_PEOPLE_PER_TENANT, pick(RuleName.MAX_PEOPLE_PER_TENANT)
            ),
            lottery_frequency=_as_frequency(pick(RuleName.LOTTERY_FREQUENCY)),
        )

    def differences(self, other: CommunityRules) -> list[tuple[RuleName, RuleValue, RuleValue]]:
        """`(rule, value here, value in other)` for every rule whose value differs."""
        return [
            (name, self.value(name), other.value(name))
            for name in RuleName
            if self.value(name) != other.value(name)
        ]


def _as_bool(name: RuleName, value: RuleValue) -> bool:
    if not isinstance(value, bool):
        raise InvalidRules(f"{name} must be true or false")
    return value


def _as_int(name: RuleName, value: RuleValue) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidRules(f"{name} must be a whole number")
    return value


def _as_frequency(value: RuleValue) -> LotteryFrequency:
    if not isinstance(value, LotteryFrequency):
        allowed = ", ".join(f.value for f in LotteryFrequency)
        raise InvalidRules(f"{RuleName.LOTTERY_FREQUENCY} must be one of: {allowed}")
    return value


# Every field is a rule, and every rule is a field.
assert {f.name for f in fields(CommunityRules)} == {n.value for n in RuleName}


def rule_text(value: RuleValue) -> str:
    """How a value is written in the audit: `true`/`false`, digits, or the frequency."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, LotteryFrequency):
        return value.value
    return str(value)


@dataclass(frozen=True, slots=True)
class RuleChange:
    """Written once and never changed or deleted. `changed_by` is an account id."""

    id: RuleChangeId
    community_id: CommunityId
    rule: RuleName
    previous: str
    new: str
    changed_by: UUID
    changed_at: datetime

    def __post_init__(self) -> None:
        if self.previous == self.new:
            raise InvalidRules("An unchanged rule is not audited")
        if self.changed_at.utcoffset() != timedelta(0):
            raise InvalidRules("changed_at must be in UTC")
