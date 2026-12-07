"""The LoadUnits use case with fake repositories and a manual clock."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from tests.communities.unit.fakes import FakeCommunities

from mi_conjunto.communities.application.load_units import (
    MAX_REPORTED_ERRORS,
    MAX_UNIT_ROWS,
    CommunityNotFound,
    DuplicateUnits,
    InvalidUnitsLoad,
    LoadInProgress,
    LoadReport,
    LoadUnits,
    SkippedRow,
    TotalAboveLimit,
    UnitsFileTooLarge,
    stage_units,
)
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.rules import CommunityRules
from mi_conjunto.communities.domain.unit import Unit, UnitId
from mi_conjunto.communities.domain.unit_csv import InvalidUnitsFile
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
COMMUNITY = CommunityId(UUID("00000000-0000-4000-8000-000000000001"))
HEADER = "tower,number,coefficient"


class FakeRules:
    def __init__(self, tolerance: str = "0.05") -> None:
        self.rules = CommunityRules(coefficient_tolerance=Decimal(tolerance))

    def get(self, community_id: CommunityId) -> CommunityRules:
        return self.rules

    def lock(self, community_id: CommunityId) -> CommunityRules:
        raise AssertionError("a load only reads the rules")

    def save(self, community_id: CommunityId, rules: CommunityRules) -> None:
        raise AssertionError("a load never writes the rules")


class FakeUnits:
    def __init__(self, existing: list[Unit] | None = None) -> None:
        self.saved = list(existing or [])

    def add(self, unit: Unit) -> bool:
        if any((u.tower, u.number) == (unit.tower, unit.number) for u in self.saved):
            return False
        self.saved.append(unit)
        return True

    def coefficients_by_key(self, community_id: CommunityId) -> dict[tuple[str, str], Decimal]:
        return {(u.tower, u.number): u.coefficient for u in self.saved}

    def coefficients(
        self, community_id: CommunityId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, Decimal]:
        return {}

    def get(self, community_id: CommunityId, unit_id: UnitId) -> Unit | None:
        return None

    def list(self, community_id: CommunityId) -> list[Unit]:
        return self.saved

    def set_coefficient(
        self, community_id: CommunityId, unit_id: UnitId, coefficient: Decimal
    ) -> None:
        raise AssertionError("a load never changes a coefficient")


def load(
    lines: Iterable[str], units: FakeUnits, known: bool = True, tolerance: str = "0.05"
) -> LoadReport:
    clock = ManualClock(NOW)
    with stage_units(COMMUNITY, lines, clock) as staged:
        return LoadUnits(FakeCommunities(known), units, FakeRules(tolerance), clock, uuid4)(
            COMMUNITY, staged
        )


def run(lines: Iterable[str], units: FakeUnits | None = None, known: bool = True) -> FakeUnits:
    units = units or FakeUnits()
    load(lines, units, known)
    return units


def test_units_adding_up_to_exactly_100_are_loaded() -> None:
    units = run([HEADER, "A,1,33.333334", "A,2,33.333333", "A,3,33.333333"])
    assert [u.coefficient for u in units.saved] == [
        Decimal("33.333334"),
        Decimal("33.333333"),
        Decimal("33.333333"),
    ]
    assert all(u.created_at == NOW and u.community_id == COMMUNITY for u in units.saved)


def test_a_total_below_100_is_loaded_and_reported() -> None:
    units = FakeUnits()
    report = load([HEADER, "A,1,50", "A,2,49.999999"], units)
    assert report == LoadReport(2, (), Decimal("99.999999"))
    assert len(units.saved) == 2


def test_a_file_above_100_plus_the_tolerance_is_rejected_with_the_total_it_would_reach() -> None:
    units = FakeUnits()
    with pytest.raises(TotalAboveLimit) as raised:
        load([HEADER, "A,1,50", "A,2,50.050001"], units)
    assert raised.value.total == Decimal("100.050001")
    assert raised.value.limit == Decimal("100.05")
    assert "100.050001" in str(raised.value)
    assert "above 100.05" in str(raised.value)
    assert units.saved == []


def test_a_total_within_the_tolerance_above_100_is_loaded_and_reported() -> None:
    units = FakeUnits()
    report = load([HEADER, "A,1,50", "A,2,50.05"], units)
    assert report == LoadReport(2, (), Decimal("100.05"))
    assert len(units.saved) == 2


def test_a_zero_tolerance_requires_100_at_most() -> None:
    units = FakeUnits()
    with pytest.raises(TotalAboveLimit) as raised:
        load([HEADER, "A,1,50", "A,2,50.000001"], units, tolerance="0")
    assert raised.value.limit == Decimal(100)
    assert units.saved == []


def test_the_tolerance_in_force_decides_not_the_default() -> None:
    units = FakeUnits()
    report = load([HEADER, "A,1,50", "A,2,50.5"], units, tolerance="1")
    assert report.total_coefficient == Decimal("100.5")


def test_existing_units_are_skipped_and_reported_and_the_new_ones_created() -> None:
    units = run([HEADER, "A,1,25", "A,2,25.5"])
    report = load([HEADER, "A,1,25.000", "B,1,30", "A,2,20"], units)
    assert report == LoadReport(
        units_created=1,
        skipped=(
            SkippedRow(2, "A", "1", "Already exists"),
            SkippedRow(4, "A", "2", "Already exists with coefficient 25.5; the file has 20"),
        ),
        total_coefficient=Decimal("80.5"),
    )
    assert [(u.tower, u.number, u.coefficient) for u in units.saved] == [
        ("A", "1", Decimal("25")),
        ("A", "2", Decimal("25.5")),
        ("B", "1", Decimal("30")),
    ]


def test_a_load_where_every_row_exists_creates_nothing() -> None:
    units = run([HEADER, "A,1,100"])
    report = load([HEADER, "A,1,100"], units)
    assert report == LoadReport(0, (SkippedRow(2, "A", "1", "Already exists"),), Decimal(100))


def test_existing_units_count_towards_the_limit_and_nothing_is_inserted() -> None:
    units = run([HEADER, "A,1,60"])
    with pytest.raises(TotalAboveLimit) as raised:
        load([HEADER, "A,1,60", "B,1,20", "B,2,20.5"], units)
    assert raised.value.total == Decimal("100.5")
    assert len(units.saved) == 1


def test_a_skipped_row_with_a_different_coefficient_does_not_change_the_total() -> None:
    units = run([HEADER, "A,1,90"])
    report = load([HEADER, "A,1,10", "B,1,10"], units)
    assert report.units_created == 1
    assert report.total_coefficient == Decimal(100)
    assert units.saved[0].coefficient == Decimal(90)


def test_no_rows_is_rejected() -> None:
    with pytest.raises(InvalidUnitsLoad, match="no unit rows"):
        run([HEADER, ""])


def test_missing_header_is_rejected() -> None:
    with pytest.raises(InvalidUnitsFile):
        run([])


def test_invalid_rows_are_reported_with_their_lines() -> None:
    with pytest.raises(InvalidUnitsLoad) as raised:
        run([HEADER, "A,1,50", "A,2,0,5", "A,,50", "A,4,7.1234567", "A,5,101"])
    assert [e.line for e in raised.value.errors] == [3, 4, 5, 6]


def test_repeated_rows_are_a_duplicate_rejection_with_the_repeating_line() -> None:
    with pytest.raises(DuplicateUnits) as raised:
        run([HEADER, "A,1,50", "A,2,25", " A , 1 ,25"])
    assert [e.line for e in raised.value.errors] == [4]


def test_invalid_rows_take_precedence_over_duplicates() -> None:
    with pytest.raises(InvalidUnitsLoad):
        run([HEADER, "A,1,50", "A,1,25", "A,2,x"])


def test_an_unknown_community_is_not_found() -> None:
    with pytest.raises(CommunityNotFound):
        run([HEADER, "A,1,100"], known=False)


def test_error_reports_are_capped_and_reading_stops() -> None:
    read = 0

    def lines() -> Iterator[str]:
        nonlocal read
        yield HEADER
        for i in range(MAX_REPORTED_ERRORS * 3):
            read += 1
            yield f"A,{i},x"

    with pytest.raises(InvalidUnitsLoad) as raised:
        stage_units(COMMUNITY, lines(), ManualClock(NOW))
    assert len(raised.value.errors) == MAX_REPORTED_ERRORS
    assert raised.value.truncated
    assert read == MAX_REPORTED_ERRORS + 1


def test_staging_touches_no_repository_and_precheck_answers_early() -> None:
    with stage_units(COMMUNITY, [HEADER, "A,1,100"], ManualClock(NOW)) as staged:
        assert staged.count == 1
        assert [(r.line, r.draft.number) for r in staged.rows()] == [(2, "1")]
    clock = ManualClock(NOW)
    with pytest.raises(CommunityNotFound):
        LoadUnits(FakeCommunities(known=False), FakeUnits(), FakeRules(), clock).precheck(COMMUNITY)
    LoadUnits(FakeCommunities(), run([HEADER, "A,1,100"]), FakeRules(), clock).precheck(COMMUNITY)


def test_rows_spill_to_disk_beyond_the_memory_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("mi_conjunto.communities.application.load_units.SPOOL_MEMORY_BYTES", 10)
    units = run([HEADER, "A,1,50", "A,2,50"])
    assert len(units.saved) == 2


def test_a_duplicate_found_under_the_lock_rejects_the_load() -> None:
    clash = FakeUnits()
    clash.add = lambda unit: False  # type: ignore[method-assign]  # simulates a late conflict
    with pytest.raises(DuplicateUnits):
        run([HEADER, "A,1,100"], clash)


def test_load_in_progress_is_a_domain_error() -> None:
    assert issubclass(LoadInProgress, Exception)


def test_a_file_over_the_row_limit_is_refused_while_reading_it() -> None:
    read = 0

    def lines() -> Iterator[str]:
        nonlocal read
        yield HEADER
        for i in range(MAX_UNIT_ROWS * 2):
            read += 1
            yield f"A,{i},0.001"

    with pytest.raises(UnitsFileTooLarge):
        stage_units(COMMUNITY, lines(), ManualClock(NOW))
    assert read == MAX_UNIT_ROWS + 1  # it stops reading at the first row over the limit


def test_a_file_exactly_at_the_row_limit_is_accepted() -> None:
    rows = (f"A,{i},0.001" for i in range(MAX_UNIT_ROWS))
    with stage_units(COMMUNITY, [HEADER, *rows], ManualClock(NOW)) as staged:
        assert staged.count == MAX_UNIT_ROWS
