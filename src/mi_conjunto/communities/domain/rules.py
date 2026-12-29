"""The configurable rules of a community, their defaults and ranges, and their audit (rule 16).

Reservation rules are not here: each common area has its own (approved 2026-11-22, they
belong to `reservations`). Changing a rule never rewrites the past: this module only
answers the current value, and the module that owns an event copies the rules when it
opens it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final, NewType
from uuid import UUID

from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.shared.api import DomainError

RuleChangeId = NewType("RuleChangeId", UUID)


class InvalidRules(DomainError):
    """A rule value outside its range or of the wrong type."""


class NoticeTooShort(DomainError):
    """An event is closer than the community's minimum days of notice."""

    def __init__(self, min_days: int) -> None:
        super().__init__(f"An event needs at least {min_days} days of notice")
        self.min_days = min_days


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
    MAX_TENANTS_PER_UNIT = "max_tenants_per_unit"
    LOTTERY_FREQUENCY = "lottery_frequency"
    COEFFICIENT_TOLERANCE = "coefficient_tolerance"
    MAX_ACTIVE_VISITOR_QR_PER_UNIT = "max_active_visitor_qr_per_unit"
    MAX_ACTIVE_PASSES_PER_UNIT = "max_active_passes_per_unit"
    OUTSTANDING_ITEMS_DEADLINE_DAYS = "outstanding_items_deadline_days"
    ASSEMBLY_ENTRY_LIMIT_MINUTES = "assembly_entry_limit_minutes"


# Inclusive ranges of the numeric rules (approved 2026-11-22). The database repeats them.
INT_RANGES: Final[dict[RuleName, tuple[int, int]]] = {
    RuleName.MAX_PROXIES_PER_PERSON: (0, 5),
    RuleName.MIN_NOTICE_DAYS: (15, 60),
    RuleName.TEMPORARY_PASS_DAYS: (1, 2),
    RuleName.MAX_PEOPLE_PER_TENANT: (0, 4),
    # Approved 2026-12-04 (M8): a design default, not the project document's; residents reads it.
    RuleName.MAX_TENANTS_PER_UNIT: (1, 6),
    # Approved 2026-12-08 (M10): the gatehouse caps per unit.
    RuleName.MAX_ACTIVE_VISITOR_QR_PER_UNIT: (1, 50),
    RuleName.MAX_ACTIVE_PASSES_PER_UNIT: (1, 10),
    # Approved 2026-12-10 (M11): days before the assembly at which a unit must be in good
    # standing (at least 1, so the assembly can open the day it is held), and minutes after it
    # opens during which attendance may still be registered (0: no limit).
    RuleName.OUTSTANDING_ITEMS_DEADLINE_DAYS: (1, 30),
    RuleName.ASSEMBLY_ENTRY_LIMIT_MINUTES: (0, 1440),
}
# The coefficient tolerance, a percentage with at most three decimals (approved 2026-11-30:
# 0 to 1 %, default 0.05 %). Always kept at three decimals, so the audit text is stable.
TOLERANCE_MIN: Final = Decimal(0)
TOLERANCE_MAX: Final = Decimal(1)
TOLERANCE_DECIMALS: Final = 3
TOLERANCE_STEP: Final = Decimal(1).scaleb(-TOLERANCE_DECIMALS)
DEFAULT_TOLERANCE: Final = Decimal("0.050")
BOOL_RULES: Final = frozenset(
    {RuleName.UNIT_WITH_OUTSTANDING_ITEMS_MAY_VOTE, RuleName.TENANT_MAY_ENTER_LOTTERY}
)

RuleValue = bool | int | Decimal | LotteryFrequency


@dataclass(frozen=True, slots=True)
class CommunityRules:
    """The rules in force for one community. The field defaults are the product defaults."""

    unit_with_outstanding_items_may_vote: bool = False
    max_proxies_per_person: int = 2
    min_notice_days: int = 15
    temporary_pass_days: int = 1
    tenant_may_enter_lottery: bool = False
    max_people_per_tenant: int = 4
    max_tenants_per_unit: int = 2
    lottery_frequency: LotteryFrequency = LotteryFrequency.YEARLY
    coefficient_tolerance: Decimal = DEFAULT_TOLERANCE
    max_active_visitor_qr_per_unit: int = 10
    max_active_passes_per_unit: int = 3
    outstanding_items_deadline_days: int = 1
    assembly_entry_limit_minutes: int = 0

    def __post_init__(self) -> None:
        for name in RuleName:
            value = getattr(self, name)
            if name in BOOL_RULES:
                _as_bool(name, value)
            elif name in INT_RANGES:
                low, high = INT_RANGES[name]
                if not low <= _as_int(name, value) <= high:
                    raise InvalidRules(f"{name} must be between {low} and {high}")
            elif name is RuleName.COEFFICIENT_TOLERANCE:
                # Kept with exactly three decimals, so the audit text and comparisons are stable.
                object.__setattr__(self, name, _as_tolerance(value))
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
            max_tenants_per_unit=_as_int(
                RuleName.MAX_TENANTS_PER_UNIT, pick(RuleName.MAX_TENANTS_PER_UNIT)
            ),
            lottery_frequency=_as_frequency(pick(RuleName.LOTTERY_FREQUENCY)),
            coefficient_tolerance=_as_tolerance(pick(RuleName.COEFFICIENT_TOLERANCE)),
            max_active_visitor_qr_per_unit=_as_int(
                RuleName.MAX_ACTIVE_VISITOR_QR_PER_UNIT,
                pick(RuleName.MAX_ACTIVE_VISITOR_QR_PER_UNIT),
            ),
            max_active_passes_per_unit=_as_int(
                RuleName.MAX_ACTIVE_PASSES_PER_UNIT, pick(RuleName.MAX_ACTIVE_PASSES_PER_UNIT)
            ),
            outstanding_items_deadline_days=_as_int(
                RuleName.OUTSTANDING_ITEMS_DEADLINE_DAYS,
                pick(RuleName.OUTSTANDING_ITEMS_DEADLINE_DAYS),
            ),
            assembly_entry_limit_minutes=_as_int(
                RuleName.ASSEMBLY_ENTRY_LIMIT_MINUTES,
                pick(RuleName.ASSEMBLY_ENTRY_LIMIT_MINUTES),
            ),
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


_PLAIN_DECIMAL: Final = re.compile(
    r"[0-9]{1,3}(\.[0-9]{1,10})?"
)  # ASCII only: `\d` also matches other scripts' digits


def parse_tolerance(raw: str) -> Decimal:
    """The tolerance as the API receives it: a plain decimal string with a dot, never a
    number. Raises `InvalidRules`; the range and decimals are checked by the rules."""
    text = raw.strip()
    if not _PLAIN_DECIMAL.fullmatch(text):
        raise InvalidRules(f"{RuleName.COEFFICIENT_TOLERANCE} must be a plain decimal number")
    return Decimal(text)


def _as_tolerance(value: RuleValue) -> Decimal:
    """A percentage from 0 to 1 with at most three decimals; never rounded."""
    name = RuleName.COEFFICIENT_TOLERANCE
    if isinstance(value, bool) or not isinstance(value, Decimal):
        raise InvalidRules(f"{name} must be a decimal number")
    if not value.is_finite() or not TOLERANCE_MIN <= value <= TOLERANCE_MAX:
        raise InvalidRules(f"{name} must be between {TOLERANCE_MIN} and {TOLERANCE_MAX}")
    if value != value.quantize(TOLERANCE_STEP):
        raise InvalidRules(f"{name} has more than {TOLERANCE_DECIMALS} decimals")
    return value.quantize(TOLERANCE_STEP)


def _as_frequency(value: RuleValue) -> LotteryFrequency:
    if not isinstance(value, LotteryFrequency):
        allowed = ", ".join(f.value for f in LotteryFrequency)
        raise InvalidRules(f"{RuleName.LOTTERY_FREQUENCY} must be one of: {allowed}")
    return value


# Every field is a rule, and every rule is a field.
assert {f.name for f in fields(CommunityRules)} == {n.value for n in RuleName}


def rule_text(value: RuleValue) -> str:
    """How a value is written in the audit: `true`/`false`, digits, the frequency, or a
    decimal in plain notation."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return format(value, "f")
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
    by_platform: bool = False  # a platform administrator acted, not the community's staff

    def __post_init__(self) -> None:
        if self.previous == self.new:
            raise InvalidRules("An unchanged rule is not audited")
        if self.changed_at.utcoffset() != timedelta(0):
            raise InvalidRules("changed_at must be in UTC")


def earliest_event_at(now: datetime, rules: CommunityRules) -> datetime:
    """The first instant an event convened at `now` may take place."""
    return now + timedelta(days=rules.min_notice_days)


def check_notice_period(now: datetime, event_at: datetime, rules: CommunityRules) -> None:
    """Refuses an event closer than `rules.min_notice_days` full days (exactly that many is
    allowed). Shared by `assemblies` and `lottery` (approved 2026-12-04). Both instants are
    timezone-aware; raises `NoticeTooShort`."""
    if event_at < earliest_event_at(now, rules):
        raise NoticeTooShort(rules.min_notice_days)
