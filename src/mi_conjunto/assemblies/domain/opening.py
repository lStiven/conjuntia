"""Opening an assembly (M11.2): what is copied and what must hold. Pure: no clock, no I/O.

When an assembly opens it copies, once and for good (rule 16), the community's rules in force,
each unit's coefficient and whether the unit may vote. A later change to the rules or to a
coefficient alters nothing in it. It opens only if the administrator confirms the number of
units loaded and the coefficients total 100 % within the community's tolerance.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import Enum
from typing import Final

from mi_conjunto.assemblies.domain.assembly import Assembly
from mi_conjunto.assemblies.domain.refusal import AssemblyReason, Refusal
from mi_conjunto.communities.api import CommunityRules, UnitId
from mi_conjunto.shared.api import end_of_local_day, local_date, start_of_local_day

HUNDRED: Final = Decimal(100)
# `account_status` answers about an instant are final once it is past by more than a request
# (its caller contract), so an assembly opens only this long after the deadline.
DEADLINE_MARGIN: Final = timedelta(seconds=10)


class OpeningRefused(Refusal):
    """A rule stops the assembly from opening."""


class NotConvened(OpeningRefused):
    """The assembly is not waiting to open (already open, closed or cancelled)."""

    reason = AssemblyReason.NOT_CONVENED

    def __init__(self) -> None:
        super().__init__("The assembly is not waiting to open")


class DeadlineNotReached(OpeningRefused):
    """The good-standing deadline has not passed, so who may vote is not final yet."""

    reason = AssemblyReason.DEADLINE_NOT_REACHED

    def __init__(self, deadline: datetime) -> None:
        super().__init__(f"The assembly cannot open before {deadline.isoformat()}")
        self.deadline = deadline


class NotTheDay(OpeningRefused):
    """An assembly opens only on the day it was scheduled for, in Colombian time (author,
    2026-12-10): earlier it would freeze the coefficients and who may vote too soon, later the
    meeting has passed."""

    reason = AssemblyReason.NOT_THE_DAY

    def __init__(self, day: date, *, passed: bool) -> None:
        when = "has passed" if passed else "has not arrived"
        super().__init__(f"The assembly opens only on {day.isoformat()}, and that day {when}")
        self.day = day
        self.passed = passed


class UnitsMismatch(OpeningRefused):
    reason = AssemblyReason.UNITS_MISMATCH

    def __init__(self, confirmed: int, loaded: int) -> None:
        super().__init__(f"{confirmed} units were confirmed but the community has {loaded} loaded")
        self.confirmed = confirmed
        self.loaded = loaded


class CoefficientsOutOfTolerance(OpeningRefused):
    reason = AssemblyReason.COEFFICIENTS_OUT_OF_TOLERANCE

    def __init__(self, total: Decimal, tolerance: Decimal) -> None:
        super().__init__(
            f"The coefficients total {total} % and must be 100 % plus or minus {tolerance} %: "
            "correct them before opening"
        )
        self.total = total
        self.tolerance = tolerance


@dataclass(frozen=True, slots=True)
class UnitCopy:
    unit_id: UnitId
    coefficient: Decimal
    may_vote: bool


@dataclass(frozen=True, slots=True)
class Opening:
    total: Decimal
    units: tuple[UnitCopy, ...]
    rules: dict[str, object]  # what the community's rules were at this instant


def good_standing_deadline(scheduled_at: datetime, rules: CommunityRules) -> datetime:
    """The instant at which a unit must be in good standing: `outstanding_items_deadline_days`
    before the assembly's scheduled time."""
    return scheduled_at - timedelta(days=rules.outstanding_items_deadline_days)


def rules_snapshot(rules: CommunityRules) -> dict[str, object]:
    """The rules as plain JSON values (a decimal as text, a frequency as its name)."""

    def plain(value: object) -> object:
        if isinstance(value, Decimal):
            return format(value, "f")
        if isinstance(value, Enum):
            return value.value
        return value

    return {key: plain(value) for key, value in dataclasses.asdict(rules).items()}


@dataclass(frozen=True, slots=True)
class Terms:
    """What the community's rules mean for one assembly, for whoever takes part in it."""

    good_standing_deadline: datetime
    max_proxies_per_person: int
    unit_with_outstanding_items_may_vote: bool


def terms_of(assembly: Assembly, in_force: CommunityRules) -> Terms:
    """From the rules in force until the assembly opens, from the ones it copied afterwards."""
    rules = in_force
    if assembly.rules is not None:
        days = assembly.rules["outstanding_items_deadline_days"]
        proxies = assembly.rules["max_proxies_per_person"]
        assert isinstance(days, int) and isinstance(proxies, int)  # `rules_snapshot` wrote them
        rules = dataclasses.replace(
            in_force,
            outstanding_items_deadline_days=days,
            max_proxies_per_person=proxies,
            unit_with_outstanding_items_may_vote=(
                assembly.rules["unit_with_outstanding_items_may_vote"] is True
            ),
        )
    return Terms(
        good_standing_deadline=good_standing_deadline(assembly.scheduled_at, rules),
        max_proxies_per_person=rules.max_proxies_per_person,
        unit_with_outstanding_items_may_vote=rules.unit_with_outstanding_items_may_vote,
    )


@dataclass(frozen=True, slots=True)
class OpeningCheck:
    """Whether an assembly could open at an instant, one fact at a time. The number of units is
    not judged: the administrator confirms it."""

    units_loaded: int
    coefficient_total: Decimal
    coefficient_tolerance: Decimal
    coefficients_ok: bool
    opens_on: date  # the only day it opens, in Colombian time
    is_the_day: bool
    good_standing_deadline: datetime
    deadline_passed: bool  # by `DEADLINE_MARGIN`, so who may vote is final


def check_opening(
    *,
    scheduled_at: datetime,
    now: datetime,
    rules: CommunityRules,
    coefficients: Mapping[UnitId, Decimal],
) -> OpeningCheck:
    """The checks of an opening: `plan_opening` refuses what this says does not hold."""
    deadline = good_standing_deadline(scheduled_at, rules)
    day = local_date(scheduled_at)
    total = sum(coefficients.values(), Decimal(0))
    return OpeningCheck(
        units_loaded=len(coefficients),
        coefficient_total=total,
        coefficient_tolerance=rules.coefficient_tolerance,
        coefficients_ok=abs(total - HUNDRED) <= rules.coefficient_tolerance,
        opens_on=day,
        is_the_day=start_of_local_day(day) <= now < end_of_local_day(day),
        good_standing_deadline=deadline,
        deadline_passed=now > deadline + DEADLINE_MARGIN,
    )


def plan_opening(
    *,
    scheduled_at: datetime,
    now: datetime,
    rules: CommunityRules,
    units_confirmed: int,
    coefficients: Mapping[UnitId, Decimal],
    in_good_standing: Collection[UnitId],
) -> Opening:
    """What opening copies. Raises `DeadlineNotReached`, `NotTheDay`, `UnitsMismatch` or
    `CoefficientsOutOfTolerance`, and nothing is written then.

    A unit may vote when it was in good standing at the deadline, or when the community lets
    units with outstanding items vote (rule 8)."""
    check = check_opening(
        scheduled_at=scheduled_at, now=now, rules=rules, coefficients=coefficients
    )
    if not check.deadline_passed:
        raise DeadlineNotReached(check.good_standing_deadline + DEADLINE_MARGIN)
    if not check.is_the_day:
        raise NotTheDay(check.opens_on, passed=now > scheduled_at)
    if units_confirmed != check.units_loaded:
        raise UnitsMismatch(units_confirmed, check.units_loaded)
    if not check.coefficients_ok:
        raise CoefficientsOutOfTolerance(check.coefficient_total, check.coefficient_tolerance)
    standing = set(in_good_standing)
    units = tuple(
        UnitCopy(
            unit_id=unit,
            coefficient=coefficient,
            may_vote=unit in standing or rules.unit_with_outstanding_items_may_vote,
        )
        for unit, coefficient in coefficients.items()
    )
    return Opening(total=check.coefficient_total, units=units, rules=rules_snapshot(rules))
