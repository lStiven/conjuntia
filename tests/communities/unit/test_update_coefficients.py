"""Coefficient updates (CSV and one unit) with fake repositories and a manual clock."""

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
    DuplicateUnits,
    InvalidUnitsLoad,
    TotalAboveLimit,
    stage_units,
)
from mi_conjunto.communities.application.update_coefficients import (
    CoefficientsUpdateReport,
    UnchangedRow,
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
from mi_conjunto.communities.domain.unit import InvalidUnit, Unit, UnitId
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

    def coefficient_of(self, tower: str, number: str) -> Decimal:
        return self.coefficients_by_key(COMMUNITY)[(tower, number)]


class FakeRules:
    def __init__(self, tolerance: str = "0.05") -> None:
        self.rules = CommunityRules(coefficient_tolerance=Decimal(tolerance))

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
    lines: Iterable[str],
    units: FakeUnits,
    changes: FakeChanges,
    known: bool = True,
    tolerance: str = "0.05",
) -> CoefficientsUpdateReport:
    clock = ManualClock(NOW)
    with stage_units(COMMUNITY, lines, clock) as staged:
        return UpdateCoefficients(
            FakeCommunities(known), units, FakeRules(tolerance), changes, clock, uuid4
        )(COMMUNITY, staged, ACCOUNT)


def update_one(
    units: FakeUnits,
    changes: FakeChanges,
    unit_id: UnitId,
    coefficient: str,
    known: bool = True,
    tolerance: str = "0.05",
) -> tuple[Unit, bool, Decimal]:
    result = UpdateUnitCoefficient(
        FakeCommunities(known), units, FakeRules(tolerance), changes, ManualClock(NOW)
    )(COMMUNITY, unit_id, Decimal(coefficient), ACCOUNT)
    return result.unit, result.changed, result.total_coefficient


# CSV


def test_listed_units_change_the_others_stay_and_every_change_is_audited() -> None:
    a1, a2, b1 = unit("A", "1", "40"), unit("A", "2", "30"), unit("B", "1", "20")
    units, changes = FakeUnits(a1, a2, b1), FakeChanges()

    report = update_csv([HEADER, "A,1,45", "A,2,25.5"], units, changes)

    assert report == CoefficientsUpdateReport(2, (), Decimal("90.5"))
    assert units.coefficient_of("A", "1") == Decimal(45)
    assert units.coefficient_of("A", "2") == Decimal("25.5")
    assert units.coefficient_of("B", "1") == Decimal(20)
    assert [(c.unit_id, c.previous, c.new) for c in changes.saved] == [
        (a1.id, Decimal(40), Decimal(45)),
        (a2.id, Decimal(30), Decimal("25.5")),
    ]
    assert all(
        c.changed_by == ACCOUNT and c.changed_at == NOW and c.community_id == COMMUNITY
        for c in changes.saved
    )


def test_an_unchanged_unit_is_reported_and_not_audited() -> None:
    units, changes = FakeUnits(unit("A", "1", "40"), unit("A", "2", "30")), FakeChanges()

    report = update_csv([HEADER, "A,1,40.000", "A,2,35"], units, changes)

    assert report == CoefficientsUpdateReport(1, (UnchangedRow(2, "A", "1"),), Decimal(75))
    assert [c.new for c in changes.saved] == [Decimal(35)]


def test_unknown_units_reject_the_whole_file_with_their_lines() -> None:
    units, changes = FakeUnits(unit("A", "1", "40")), FakeChanges()

    with pytest.raises(UnknownUnits) as raised:
        update_csv([HEADER, "A,1,45", "Z,9,1", "A,2,1"], units, changes)

    assert [e.line for e in raised.value.errors] == [3, 4]
    assert not raised.value.truncated
    assert units.coefficient_of("A", "1") == Decimal(40)
    assert changes.saved == []


def test_unknown_units_are_capped_like_every_row_error() -> None:
    units, changes = FakeUnits(unit("A", "1", "1")), FakeChanges()
    lines = [HEADER, *(f"Z,{i},1" for i in range(MAX_REPORTED_ERRORS + 5))]

    with pytest.raises(UnknownUnits) as raised:
        update_csv(lines, units, changes)

    assert len(raised.value.errors) == MAX_REPORTED_ERRORS
    assert raised.value.truncated


def test_a_total_above_100_plus_the_tolerance_rejects_the_whole_file() -> None:
    units, changes = FakeUnits(unit("A", "1", "60"), unit("A", "2", "40")), FakeChanges()

    with pytest.raises(TotalAboveLimit) as raised:
        update_csv([HEADER, "A,1,59", "A,2,41.050001"], units, changes)

    assert raised.value.total == Decimal("100.050001")
    assert raised.value.limit == Decimal("100.05")
    assert units.coefficient_of("A", "1") == Decimal(60)
    assert changes.saved == []


def test_a_total_within_the_tolerance_above_100_is_accepted() -> None:
    units, changes = FakeUnits(unit("A", "1", "60"), unit("A", "2", "40")), FakeChanges()

    report = update_csv([HEADER, "A,1,60", "A,2,40.05"], units, changes)

    assert report.total_coefficient == Decimal("100.05")
    assert len(changes.saved) == 1


def test_with_a_zero_tolerance_the_file_cannot_go_above_100() -> None:
    units, changes = FakeUnits(unit("A", "1", "60"), unit("A", "2", "40")), FakeChanges()

    with pytest.raises(TotalAboveLimit) as raised:
        update_csv([HEADER, "A,2,40.000001"], units, changes, tolerance="0")

    assert raised.value.limit == Decimal(100)
    assert changes.saved == []


def test_lowering_a_coefficient_frees_room_for_raising_another() -> None:
    units, changes = FakeUnits(unit("A", "1", "60"), unit("A", "2", "40")), FakeChanges()

    report = update_csv([HEADER, "A,1,50", "A,2,50"], units, changes)

    assert report.total_coefficient == Decimal(100)
    assert len(changes.saved) == 2


def test_malformed_and_repeated_rows_are_rejected_before_any_lookup() -> None:
    units, changes = FakeUnits(unit("A", "1", "40")), FakeChanges()
    with pytest.raises(InvalidUnitsLoad):
        update_csv([HEADER, "A,1,0,5"], units, changes)
    with pytest.raises(DuplicateUnits):
        update_csv([HEADER, "A,1,10", "A,1,20"], units, changes)
    assert changes.saved == []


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


def test_one_unit_changes_and_is_audited() -> None:
    a1, a2 = unit("A", "1", "40"), unit("A", "2", "30")
    units, changes = FakeUnits(a1, a2), FakeChanges()

    updated, changed, total = update_one(units, changes, a1.id, "50")

    assert (updated.id, updated.coefficient, changed, total) == (a1.id, Decimal(50), True, 80)
    assert units.coefficient_of("A", "1") == Decimal(50)
    assert [(c.unit_id, c.previous, c.new, c.changed_by) for c in changes.saved] == [
        (a1.id, Decimal(40), Decimal(50), ACCOUNT)
    ]


def test_the_same_coefficient_is_unchanged_and_not_audited() -> None:
    a1 = unit("A", "1", "40")
    units, changes = FakeUnits(a1), FakeChanges()

    updated, changed, total = update_one(units, changes, a1.id, "40.000000")

    assert (updated, changed, total) == (a1, False, Decimal(40))
    assert changes.saved == []


def test_one_unit_cannot_take_the_total_above_100_plus_the_tolerance() -> None:
    a1, a2 = unit("A", "1", "60"), unit("A", "2", "40")
    units, changes = FakeUnits(a1, a2), FakeChanges()

    with pytest.raises(TotalAboveLimit) as raised:
        update_one(units, changes, a2.id, "40.5")

    assert raised.value.total == Decimal("100.5")
    assert raised.value.limit == Decimal("100.05")
    assert units.coefficient_of("A", "2") == Decimal(40)
    assert changes.saved == []


def test_one_unit_may_reach_100_plus_the_tolerance_and_a_wider_tolerance_allows_more() -> None:
    a1, a2 = unit("A", "1", "60"), unit("A", "2", "40")
    units, changes = FakeUnits(a1, a2), FakeChanges()

    _, changed, total = update_one(units, changes, a2.id, "40.05")
    assert (changed, total) == (True, Decimal("100.05"))

    _, changed, total = update_one(units, changes, a2.id, "40.5", tolerance="1")
    assert (changed, total) == (True, Decimal("100.5"))


def test_a_missing_unit_or_community_is_not_found() -> None:
    units, changes = FakeUnits(unit("A", "1", "40")), FakeChanges()
    with pytest.raises(UnitNotFound):
        update_one(units, changes, UnitId(uuid4()), "10")
    with pytest.raises(CommunityNotFound):
        update_one(units, changes, units.saved[0].id, "10", known=False)


@pytest.mark.parametrize("coefficient", ["0", "100.000001", "1.1234567"])
def test_an_invalid_coefficient_is_rejected_before_the_lock(coefficient: str) -> None:
    class NoLock(FakeCommunities):
        def lock(self, community_id: CommunityId) -> bool:
            raise AssertionError("validation must come first")

    a1 = unit("A", "1", "40")
    with pytest.raises(InvalidUnit):
        UpdateUnitCoefficient(
            NoLock(), FakeUnits(a1), FakeRules(), FakeChanges(), ManualClock(NOW)
        )(COMMUNITY, a1.id, Decimal(coefficient), ACCOUNT)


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
