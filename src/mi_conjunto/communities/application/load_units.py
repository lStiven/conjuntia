"""Use case: load the units of a community from a CSV (H1), in two phases.

Phase 1 (`stage_units`) reads and validates the whole body without touching the
database, so a slow upload never holds a connection or a lock. Validated rows are
spooled to a temporary file (memory up to a threshold, then disk).

Phase 2 (`LoadUnits`) is one short transaction: lock the community row, read the
units it already has, skip the rows that already exist, and insert the others if
the community's total stays at or below 100 % plus its coefficient tolerance (a
rule, default 0.05 %). All or nothing: any rejection
raises and the caller rolls back, so a rejected load leaves no unit. The caller
owns the transaction: nothing here commits.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from decimal import Decimal
from tempfile import SpooledTemporaryFile
from types import TracebackType
from typing import IO, Final, Self
from uuid import UUID, uuid4

from mi_conjunto.communities.application.ports import (
    CommunityRepository,
    RulesRepository,
    UnitRepository,
)
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.unit import InvalidUnit, Unit, UnitId
from mi_conjunto.communities.domain.unit_csv import UnitDraft, read_units
from mi_conjunto.shared.api import Clock, DomainError

TOTAL_COEFFICIENT: Final = Decimal(100)
# Totals are reported with the six decimals of the `unit.coefficient` column.
COEFFICIENT_SCALE: Final = Decimal("0.000001")
MAX_REPORTED_ERRORS: Final = 20
# Default of the row limit; the real one is `RequestLimitSettings.units_csv_max_rows`.
MAX_UNIT_ROWS: Final = 5_000
# Validated rows stay in memory up to this many bytes, then spill to disk.
SPOOL_MEMORY_BYTES: Final = 1_048_576


class CommunityNotFound(DomainError):
    """No community has this id."""


class LoadInProgress(DomainError):
    """Another load or coefficient update holds the community lock; the wait timed out."""


class RowError:
    __slots__ = ("line", "message")

    def __init__(self, line: int, message: str) -> None:
        self.line = line
        self.message = message


class UnitsLoadRejected(DomainError):
    def __init__(
        self, message: str, errors: tuple[RowError, ...] = (), *, truncated: bool = False
    ) -> None:
        super().__init__(message)
        self.message = message
        self.errors = errors
        self.truncated = truncated


class InvalidUnitsLoad(UnitsLoadRejected):
    """Invalid rows or no rows at all."""


class DuplicateUnits(UnitsLoadRejected):
    """Rows repeating a (tower, number) already seen."""


class UnitsFileTooLarge(DomainError):
    """The file has more rows than a community needs: 413."""


class TotalAboveLimit(DomainError):
    """The change would take the community's coefficients above 100 % plus its tolerance."""

    def __init__(self, total: Decimal, limit: Decimal = TOTAL_COEFFICIENT) -> None:
        super().__init__(
            f"The community's coefficients would add up to {_plain(total)}, above {_plain(limit)}"
        )
        self.total = total
        self.limit = limit


@dataclass(frozen=True, slots=True)
class StagedRow:
    line: int
    draft: UnitDraft


@dataclass(frozen=True, slots=True)
class SkippedRow:
    line: int
    tower: str
    number: str
    reason: str


@dataclass(frozen=True, slots=True)
class LoadReport:
    units_created: int
    skipped: tuple[SkippedRow, ...]
    total_coefficient: Decimal


def _plain(value: Decimal) -> str:
    """`25.000000` and `25` read the same: no trailing zeros, never an exponent."""
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


class StagedUnits:
    """Validated rows waiting in a spool file. Close it (context manager) when done."""

    def __init__(self, spool: IO[str], count: int) -> None:
        self._spool = spool
        self.count = count

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._spool.close()

    def rows(self) -> Iterator[StagedRow]:
        self._spool.seek(0)
        for entry in self._spool:
            line, tower, number, coefficient = json.loads(entry)
            yield StagedRow(line, UnitDraft(tower, number, Decimal(coefficient)))


def stage_units(  # noqa: C901 - debt from before C90 (2026-12-15)
    community_id: CommunityId,
    lines: Iterable[str],
    clock: Clock,
    new_id: Callable[[], UUID] = uuid4,
    max_rows: int = MAX_UNIT_ROWS,
) -> StagedUnits:
    """Phase 1: validate everything, touch no database. Raises a rejection or returns the spool."""
    invalid: list[RowError] = []
    duplicated: list[RowError] = []
    seen: set[tuple[str, str]] = set()  # memory grows with the number of units, not bytes
    count = 0
    rows_read = 0
    truncated = False
    spool = SpooledTemporaryFile(  # noqa: SIM115 - closed by StagedUnits or on rejection
        max_size=SPOOL_MEMORY_BYTES, mode="w+", encoding="utf-8"
    )
    try:
        for outcome in read_units(lines):
            rows_read += 1
            if rows_read > max_rows:
                raise UnitsFileTooLarge(f"The file has more than {max_rows} rows")
            if len(invalid) + len(duplicated) >= MAX_REPORTED_ERRORS:
                truncated = True
                break
            if outcome.draft is None:
                invalid.append(RowError(outcome.line, outcome.error or "Invalid row"))
                continue
            draft = outcome.draft
            try:
                Unit(
                    id=UnitId(new_id()),
                    community_id=community_id,
                    tower=draft.tower,
                    number=draft.number,
                    coefficient=draft.coefficient,
                    created_at=clock.now(),
                )
            except InvalidUnit as error:
                invalid.append(RowError(outcome.line, str(error)))
                continue
            key = (draft.tower, draft.number)
            if key in seen:
                duplicated.append(
                    RowError(outcome.line, "Repeats the tower and number of a row above")
                )
                continue
            seen.add(key)
            row = [outcome.line, draft.tower, draft.number, str(draft.coefficient)]
            spool.write(json.dumps(row) + "\n")
            count += 1

        if invalid:
            raise InvalidUnitsLoad("Some rows are invalid", tuple(invalid), truncated=truncated)
        if duplicated:
            raise DuplicateUnits(
                "Some rows repeat a tower and number", tuple(duplicated), truncated=truncated
            )
        if count == 0:
            raise InvalidUnitsLoad("The file has no unit rows")
    except BaseException:
        spool.close()
        raise
    return StagedUnits(spool, count)


def coefficient_limit(tolerance: Decimal) -> Decimal:
    """The most a community's coefficients may total: 100 % plus its tolerance."""
    return TOTAL_COEFFICIENT + tolerance


class LoadUnits:
    def __init__(
        self,
        communities: CommunityRepository,
        units: UnitRepository,
        rules: RulesRepository,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._communities = communities
        self._units = units
        self._rules = rules
        self._clock = clock
        self._new_id = new_id

    def precheck(self, community_id: CommunityId) -> None:
        """Cheap early answer, without a lock; `__call__` repeats it under the lock."""
        if self._communities.get(community_id) is None:
            raise CommunityNotFound("Community not found")

    def __call__(self, community_id: CommunityId, staged: StagedUnits) -> LoadReport:
        """Phase 2. Raises `LoadInProgress` if the community lock cannot be had in time."""
        # The lock serialises every load (and, later, every coefficient update) of this
        # community, so the total read below cannot change before the commit.
        if not self._communities.lock(community_id):
            raise CommunityNotFound("Community not found")
        existing = self._units.coefficients_by_key(community_id)
        total = sum(existing.values(), Decimal(0))
        skipped: list[SkippedRow] = []
        for row in staged.rows():
            key = (row.draft.tower, row.draft.number)
            if key in existing:
                skipped.append(_skipped(row, existing[key]))
            else:
                total += row.draft.coefficient
        total = total.quantize(COEFFICIENT_SCALE)  # exact: coefficients have <= 6 decimals
        # Read under the community lock, which every change of the tolerance takes too.
        limit = coefficient_limit(self._rules.get(community_id).coefficient_tolerance)
        if total > limit:
            raise TotalAboveLimit(total, limit)

        created = 0
        for row in staged.rows():
            if (row.draft.tower, row.draft.number) in existing:
                continue
            unit = Unit(
                id=UnitId(self._new_id()),
                community_id=community_id,
                tower=row.draft.tower,
                number=row.draft.number,
                coefficient=row.draft.coefficient,
                created_at=self._clock.now(),
            )
            if not self._units.add(unit):  # impossible under the lock; never skip silently
                raise DuplicateUnits("Some rows repeat a tower and number")
            created += 1
        return LoadReport(created, tuple(skipped), total)


def _skipped(row: StagedRow, stored: Decimal) -> SkippedRow:
    reason = "Already exists"
    if stored != row.draft.coefficient:
        reason += (
            f" with coefficient {_plain(stored)}; the file has {_plain(row.draft.coefficient)}"
        )
    return SkippedRow(row.line, row.draft.tower, row.draft.number, reason)
