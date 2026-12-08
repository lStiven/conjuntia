"""Opening and closing outstanding items from a CSV file (H8).

All or nothing: a row that cannot be applied (unknown unit, invalid data) rejects the whole file
and writes nothing. Closing is the exception for a unit that has nothing open: that is reported
and skipped, since two administrators closing the same debts is not a mistake. Nothing commits
here: the route does, once.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Final
from uuid import UUID, uuid4

from mi_conjunto.account_status.application.ports import ItemRepository, UnitDirectory
from mi_conjunto.account_status.domain.item import InvalidItem, ItemId, OutstandingItem
from mi_conjunto.account_status.domain.items_csv import (
    CloseDraft,
    InvalidItemsFile,
    OpenDraft,
    RowOutcome,
    read_close,
    read_open,
)
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import Clock, DomainError, local_date

MAX_REPORTED_ERRORS: Final = 20
MAX_ITEM_ROWS: Final = 5_000


@dataclass(frozen=True, slots=True)
class RowError:
    line: int
    message: str


class ItemsFileRejected(DomainError):
    """Rows that cannot be applied; nothing was written."""

    def __init__(self, errors: list[RowError], *, truncated: bool) -> None:
        super().__init__("The file has rows that cannot be applied")
        self.errors = errors
        self.truncated = truncated


class ItemsFileTooLarge(DomainError):
    """More rows than the limit."""


@dataclass(frozen=True, slots=True)
class OpenReport:
    items_opened: int


@dataclass(frozen=True, slots=True)
class SkippedRow:
    line: int
    reason: str


@dataclass(frozen=True, slots=True)
class CloseReport:
    items_closed: int
    skipped: list[SkippedRow]


class ItemsCsv:
    def __init__(
        self,
        items: ItemRepository,
        units: UnitDirectory,
        clock: Clock,
        *,
        max_rows: int = MAX_ITEM_ROWS,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._items = items
        self._units = units
        self._clock = clock
        self._max_rows = max_rows
        self._new_id = new_id

    def read_open(self, lines: Iterable[str]) -> list[Row[OpenDraft]]:
        """Phase 1: reads and validates every line, touching no database."""
        return self._read(read_open(lines))[0]

    def read_close(self, lines: Iterable[str]) -> list[Row[CloseDraft]]:
        return self._read(read_close(lines))[0]

    def open_items(
        self, community_id: CommunityId, lines: Iterable[str], *, by: UUID, by_platform: bool
    ) -> OpenReport:
        return self.apply_open(community_id, self.read_open(lines), by=by, by_platform=by_platform)

    def apply_open(
        self,
        community_id: CommunityId,
        rows: list[Row[OpenDraft]],
        *,
        by: UUID,
        by_platform: bool,
    ) -> OpenReport:
        errors: list[RowError] = []
        ids = self._units.ids_by_key(community_id, {(r.draft.tower, r.draft.number) for r in rows})
        now = self._clock.now()
        today = local_date(now)
        opened: list[OutstandingItem] = []
        for row in rows:
            draft = row.draft
            unit_id = ids.get((draft.tower, draft.number))
            if unit_id is None:
                errors.append(RowError(row.line, "The unit does not exist in this community"))
                continue
            try:
                opened.append(
                    OutstandingItem.open(
                        id=ItemId(self._new_id()),
                        community_id=community_id,
                        unit_id=unit_id,
                        kind=draft.kind,
                        reason=draft.reason,
                        incurred_on=draft.incurred_on or today,
                        now=now,
                        by=by,
                        by_platform=by_platform,
                    )
                )
            except InvalidItem as error:
                errors.append(RowError(row.line, str(error)))
        self._reject_if(errors)
        for item in opened:
            self._items.add(item)
        return OpenReport(len(opened))

    def close_items(
        self, community_id: CommunityId, lines: Iterable[str], *, by: UUID, by_platform: bool
    ) -> CloseReport:
        return self.apply_close(
            community_id, self.read_close(lines), by=by, by_platform=by_platform
        )

    def apply_close(
        self,
        community_id: CommunityId,
        rows: list[Row[CloseDraft]],
        *,
        by: UUID,
        by_platform: bool,
    ) -> CloseReport:
        errors: list[RowError] = []
        ids = self._units.ids_by_key(community_id, {(r.draft.tower, r.draft.number) for r in rows})
        targets: list[tuple[int, UnitId, CloseDraft]] = []
        for row in rows:
            unit_id = ids.get((row.draft.tower, row.draft.number))
            if unit_id is None:
                errors.append(RowError(row.line, "The unit does not exist in this community"))
            else:
                targets.append((row.line, unit_id, row.draft))
        self._reject_if(errors)
        now = self._clock.now()
        closed = 0
        skipped: list[SkippedRow] = []
        # In one fixed order, so two files listing the same units in different orders queue on
        # each other's row locks instead of deadlocking.
        for line, unit_id, draft in sorted(targets, key=lambda t: (str(t[1]), t[0])):
            count = self._items.close_open(community_id, unit_id, draft.kind, now, by, by_platform)
            closed += count
            if count == 0:
                skipped.append(SkippedRow(line, "The unit has nothing open"))
        skipped.sort(key=lambda s: s.line)
        return CloseReport(closed, skipped)

    def _read[D: (OpenDraft, CloseDraft)](
        self, outcomes: Iterable[RowOutcome[D]]
    ) -> tuple[list[Row[D]], list[RowError]]:
        rows: list[Row[D]] = []
        errors: list[RowError] = []
        count = 0
        for outcome in outcomes:
            count += 1
            if count > self._max_rows:
                raise ItemsFileTooLarge(f"The file has more than {self._max_rows} rows")
            if outcome.draft is not None:
                rows.append(Row(outcome.line, outcome.draft))
            elif outcome.error is not None:
                errors.append(RowError(outcome.line, outcome.error))
        if count == 0:
            raise InvalidItemsFile("The file has no rows")
        self._reject_if(errors)
        return rows, errors

    @staticmethod
    def _reject_if(errors: list[RowError]) -> None:
        if errors:
            errors.sort(key=lambda e: e.line)
            raise ItemsFileRejected(
                errors[:MAX_REPORTED_ERRORS], truncated=len(errors) > MAX_REPORTED_ERRORS
            )


@dataclass(frozen=True, slots=True)
class Row[D]:
    line: int
    draft: D
