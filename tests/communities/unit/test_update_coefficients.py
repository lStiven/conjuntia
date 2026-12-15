"""Coefficient updates (CSV and one unit) with fake repositories and a manual clock.

The totals, the tolerance, the audit and the invalid coefficients are checked through the
API and PostgreSQL in tests/communities/integration; here only what a request cannot set up.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from tests.communities.unit.fakes import FakeCommunities

from mi_conjunto.communities.application.load_units import (
    MAX_REPORTED_ERRORS,
    CommunityNotFound,
    stage_units,
)
from mi_conjunto.communities.application.update_coefficients import (
    CoefficientsUpdateReport,
    UnitNotFound,
    UnknownUnits,
    UpdateCoefficients,
    UpdateUnitCoefficient,
)
from mi_conjunto.communities.domain.coefficient_change import (
    CoefficientChange,
    CoefficientChangeId,
    InvalidCoefficientChange,
)
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.rules import CommunityRules
from mi_conjunto.communities.domain.unit import Unit, UnitId
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
COMMUNITY = CommunityId(UUID("00000000-0000-4000-8000-000000000001"))
ACCOUNT = UUID("00000000-0000-4000-8000-0000000000aa")
HEADER = "tower,number,coefficient"


def unit(tower: str, number: str, coefficient: str) -> Unit:
    return Unit(UnitId(uuid4()), COMMUNITY, tower, number, Decimal(coefficient), NOW)


class FakeUnits:
    def __init__(self, *units: Unit) -> None:
        self.saved = list(units)

    def add(self, unit: Unit) -> bool:
        raise AssertionError("an update never adds units")

    def coefficients_by_key(self, community_id: CommunityId) -> dict[tuple[str, str], Decimal]:
        return {(u.tower, u.number): u.coefficient for u in self.saved}

    def coefficients(
        self, community_id: CommunityId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, Decimal]:
        return {}

    def get(self, community_id: CommunityId, unit_id: UnitId) -> Unit | None:
        return next((u for u in self.saved if u.id == unit_id), None)

    def list(self, community_id: CommunityId) -> list[Unit]:
        return list(self.saved)

    def set_coefficient(
        self, community_id: CommunityId, unit_id: UnitId, coefficient: Decimal
    ) -> None:
        self.saved = [
            replace(u, coefficient=coefficient) if u.id == unit_id else u for u in self.saved
        ]


class FakeRules:
    def __init__(self) -> None:
        self.rules = CommunityRules()

    def get(self, community_id: CommunityId) -> CommunityRules:
        return self.rules

    def lock(self, community_id: CommunityId) -> CommunityRules:
        raise AssertionError("a coefficient update only reads the rules")

    def save(self, community_id: CommunityId, rules: CommunityRules) -> None:
        raise AssertionError("a coefficient update never writes the rules")


class FakeChanges:
    def __init__(self) -> None:
        self.saved: list[CoefficientChange] = []

    def add(self, change: CoefficientChange) -> None:
        self.saved.append(change)


def update_csv(
    lines: Iterable[str], units: FakeUnits, changes: FakeChanges, known: bool = True
) -> CoefficientsUpdateReport:
    clock = ManualClock(NOW)
    with stage_units(COMMUNITY, lines, clock) as staged:
        return UpdateCoefficients(
            FakeCommunities(known), units, FakeRules(), changes, clock, uuid4
        )(COMMUNITY, staged, ACCOUNT)


def update_one(
    units: FakeUnits, changes: FakeChanges, unit_id: UnitId, coefficient: str, known: bool = True
) -> None:
    UpdateUnitCoefficient(FakeCommunities(known), units, FakeRules(), changes, ManualClock(NOW))(
        COMMUNITY, unit_id, Decimal(coefficient), ACCOUNT
    )


# CSV


def test_unknown_units_are_capped_like_every_row_error() -> None:
    units, changes = FakeUnits(unit("A", "1", "1")), FakeChanges()
    lines = [HEADER, *(f"Z,{i},1" for i in range(MAX_REPORTED_ERRORS + 5))]

    with pytest.raises(UnknownUnits) as raised:
        update_csv(lines, units, changes)

    assert len(raised.value.errors) == MAX_REPORTED_ERRORS
    assert raised.value.truncated


def test_an_unknown_community_is_not_found() -> None:
    units, changes = FakeUnits(), FakeChanges()
    with pytest.raises(CommunityNotFound):
        update_csv([HEADER, "A,1,1"], units, changes, known=False)
    with pytest.raises(CommunityNotFound):
        UpdateCoefficients(
            FakeCommunities(known=False), units, FakeRules(), changes, ManualClock(NOW)
        ).precheck(COMMUNITY)
    UpdateCoefficients(FakeCommunities(), units, FakeRules(), changes, ManualClock(NOW)).precheck(
        COMMUNITY
    )


# One unit


def test_a_missing_unit_or_community_is_not_found() -> None:
    units, changes = FakeUnits(unit("A", "1", "40")), FakeChanges()
    with pytest.raises(UnitNotFound):
        update_one(units, changes, UnitId(uuid4()), "10")
    with pytest.raises(CommunityNotFound):
        update_one(units, changes, units.saved[0].id, "10", known=False)


# The audit record


def test_an_audit_record_needs_a_real_change_and_a_utc_time() -> None:
    def change(previous: str, new: str, at: datetime) -> CoefficientChange:
        return CoefficientChange(
            CoefficientChangeId(uuid4()),
            COMMUNITY,
            UnitId(uuid4()),
            Decimal(previous),
            Decimal(new),
            ACCOUNT,
            at,
        )

    change("1", "2", NOW)
    with pytest.raises(InvalidCoefficientChange, match="unchanged"):
        change("1", "1.000", NOW)
    with pytest.raises(InvalidCoefficientChange, match="UTC"):
        change("1", "2", NOW.astimezone(timezone(timedelta(hours=-5))))
