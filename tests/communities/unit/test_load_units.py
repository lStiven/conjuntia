"""The LoadUnits use case with fake repositories and a manual clock.

The totals, the tolerance, skipped rows and the row limit are checked through the API and
PostgreSQL in tests/communities/integration; here only what a request cannot set up.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from tests.communities.unit.fakes import FakeCommunities

from mi_conjunto.communities.application.load_units import (
    MAX_REPORTED_ERRORS,
    CommunityNotFound,
    DuplicateUnits,
    InvalidUnitsLoad,
    LoadReport,
    LoadUnits,
    stage_units,
)
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.rules import CommunityRules
from mi_conjunto.communities.domain.unit import Unit, UnitId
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


def load(lines: Iterable[str], units: FakeUnits, known: bool = True) -> LoadReport:
    clock = ManualClock(NOW)
    with stage_units(COMMUNITY, lines, clock) as staged:
        return LoadUnits(FakeCommunities(known), units, FakeRules(), clock, uuid4)(
            COMMUNITY, staged
        )


def run(lines: Iterable[str], units: FakeUnits | None = None, known: bool = True) -> FakeUnits:
    units = units or FakeUnits()
    load(lines, units, known)
    return units


def test_no_rows_is_rejected() -> None:
    with pytest.raises(InvalidUnitsLoad, match="no unit rows"):
        run([HEADER, ""])


def test_invalid_rows_are_reported_with_their_lines() -> None:
    with pytest.raises(InvalidUnitsLoad) as raised:
        run([HEADER, "A,1,50", "A,2,0,5", "A,,50", "A,4,7.1234567", "A,5,101"])
    assert [e.line for e in raised.value.errors] == [3, 4, 5, 6]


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


def test_a_duplicate_found_under_the_lock_rejects_the_load() -> None:
    clash = FakeUnits()
    clash.add = lambda unit: False  # type: ignore[method-assign]  # simulates a late conflict
    with pytest.raises(DuplicateUnits):
        run([HEADER, "A,1,100"], clash)
