"""Use case: load the units of a community from a CSV (H1), in two phases.

Phase 1 (`stage_units`) reads and validates the whole body without touching the
database, so a slow upload never holds a connection or a lock. Validated rows are
spooled to a temporary file (memory up to a threshold, then disk).

Phase 2 (`LoadUnits`) is one short transaction: lock the community row, check
nothing was loaded yet, insert the spooled rows. All or nothing: any rejection
raises and the caller rolls back, so a rejected load leaves no unit. The caller
owns the transaction: nothing here commits.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Iterator
from decimal import Decimal
from tempfile import SpooledTemporaryFile
from types import TracebackType
from typing import IO, Final, Self
from uuid import UUID, uuid4

from mi_conjunto.communities.application.ports import CommunityRepository, UnitRepository
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.unit import InvalidUnit, Unit, UnitId
from mi_conjunto.communities.domain.unit_csv import UnitDraft, read_units
from mi_conjunto.shared.api import Clock, DomainError

TOTAL_COEFFICIENT: Final = Decimal(100)
MAX_REPORTED_ERRORS: Final = 20
# Validated rows stay in memory up to this many bytes, then spill to disk.
SPOOL_MEMORY_BYTES: Final = 1_048_576


class CommunityNotFound(DomainError):
    """No community has this id."""


class UnitsAlreadyLoaded(DomainError):
    """The community already has units; a community's units are loaded once."""


class LoadInProgress(DomainError):
    """Another load of this community holds its lock; the lock wait timed out."""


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
    """Invalid rows, header, emptiness or coefficients not adding up to 100."""


class DuplicateUnits(UnitsLoadRejected):
    """Rows repeating a (tower, number) already seen."""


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

    def drafts(self) -> Iterator[UnitDraft]:
        self._spool.seek(0)
        for line in self._spool:
            tower, number, coefficient = json.loads(line)
            yield UnitDraft(tower, number, Decimal(coefficient))


def stage_units(
    community_id: CommunityId,
    lines: Iterable[str],
    clock: Clock,
    new_id: Callable[[], UUID] = uuid4,
) -> StagedUnits:
    """Phase 1: validate everything, touch no database. Raises a rejection or returns the spool."""
    invalid: list[RowError] = []
    duplicated: list[RowError] = []
    seen: set[tuple[str, str]] = set()  # memory grows with the number of units, not bytes
    total = Decimal(0)
    count = 0
    truncated = False
    spool = SpooledTemporaryFile(  # noqa: SIM115 - closed by StagedUnits or on rejection
        max_size=SPOOL_MEMORY_BYTES, mode="w+", encoding="utf-8"
    )
    try:
        for outcome in read_units(lines):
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
            spool.write(json.dumps([draft.tower, draft.number, str(draft.coefficient)]) + "\n")
            total += draft.coefficient
            count += 1

        if invalid:
            raise InvalidUnitsLoad("Some rows are invalid", tuple(invalid), truncated=truncated)
        if duplicated:
            raise DuplicateUnits(
                "Some rows repeat a tower and number", tuple(duplicated), truncated=truncated
            )
        if count == 0:
            raise InvalidUnitsLoad("The file has no unit rows")
        if total != TOTAL_COEFFICIENT:
            raise InvalidUnitsLoad(f"The coefficients add up to {total}, not exactly 100")
    except BaseException:
        spool.close()
        raise
    return StagedUnits(spool, count)


class LoadUnits:
    def __init__(
        self,
        communities: CommunityRepository,
        units: UnitRepository,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._communities = communities
        self._units = units
        self._clock = clock
        self._new_id = new_id

    def precheck(self, community_id: CommunityId) -> None:
        """Cheap early answer, without a lock; `__call__` repeats it under the lock."""
        if self._communities.get(community_id) is None:
            raise CommunityNotFound("Community not found")
        if self._units.exists(community_id):
            raise UnitsAlreadyLoaded("The community already has units")

    def __call__(self, community_id: CommunityId, staged: StagedUnits) -> int:
        """Phase 2. Raises `LoadInProgress` if the community lock cannot be had in time."""
        if not self._communities.lock(community_id):
            raise CommunityNotFound("Community not found")
        if self._units.exists(community_id):
            raise UnitsAlreadyLoaded("The community already has units")
        for draft in staged.drafts():
            unit = Unit(
                id=UnitId(self._new_id()),
                community_id=community_id,
                tower=draft.tower,
                number=draft.number,
                coefficient=draft.coefficient,
                created_at=self._clock.now(),
            )
            if not self._units.add(unit):
                raise DuplicateUnits("Some rows repeat a tower and number")
        return staged.count
