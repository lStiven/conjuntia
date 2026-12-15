"""Reading the two CSV files of outstanding items (H8).

- Opening: header `tower,number,kind,reason,incurred_on`; an empty `incurred_on` means today.
- Closing: header `tower,number,kind`; an empty `kind` closes every open item of the unit.

Pure and lazy: one outcome per data row, never holding the file. Messages never echo what a cell
holds (a reason can name a person).
"""

from __future__ import annotations

import csv
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from typing import Final

from mi_conjunto.account_status.domain.item import ItemKind
from mi_conjunto.shared.api import DomainError

OPEN_HEADER: Final = ("tower", "number", "kind", "reason", "incurred_on")
CLOSE_HEADER: Final = ("tower", "number", "kind")
_DATE: Final = re.compile(r"\d{4}-\d{2}-\d{2}")


class InvalidItemsFile(DomainError):
    """The file as a whole is unusable (missing or wrong header, no rows)."""


@dataclass(frozen=True, slots=True)
class OpenDraft:
    tower: str
    number: str
    kind: ItemKind
    reason: str
    incurred_on: date | None  # None: today, decided by the use case


@dataclass(frozen=True, slots=True)
class CloseDraft:
    tower: str
    number: str
    kind: ItemKind | None  # None: every open item of the unit


@dataclass(frozen=True, slots=True)
class RowOutcome[T]:
    """Exactly one of `draft` and `error` is set; `line` is 1-based, the header being line 1."""

    line: int
    draft: T | None = None
    error: str | None = None


def _text(value: str) -> str:
    return " ".join(value.split())


def _kind(raw: str) -> ItemKind:
    try:
        return ItemKind(raw.strip().lower())
    except ValueError:
        allowed = ", ".join(kind.value for kind in ItemKind)
        raise ValueError(f"The kind must be one of: {allowed}") from None


def _parse_open(fields: list[str]) -> OpenDraft:
    kind = _kind(fields[2])
    raw_date = fields[4].strip()
    incurred_on: date | None = None
    if raw_date:
        if not _DATE.fullmatch(raw_date):
            raise ValueError("The date must be YYYY-MM-DD")
        try:
            incurred_on = date.fromisoformat(raw_date)
        except ValueError:
            raise ValueError("The date does not exist") from None
    if not _text(fields[1]):
        raise ValueError("The number is required")
    return OpenDraft(_text(fields[0]), _text(fields[1]), kind, fields[3], incurred_on)


def _parse_close(fields: list[str]) -> CloseDraft:
    if not _text(fields[1]):
        raise ValueError("The number is required")
    kind = _kind(fields[2]) if fields[2].strip() else None
    return CloseDraft(_text(fields[0]), _text(fields[1]), kind)


def read_open(lines: Iterable[str]) -> Iterator[RowOutcome[OpenDraft]]:
    return _read(lines, OPEN_HEADER, _parse_open)


def read_close(lines: Iterable[str]) -> Iterator[RowOutcome[CloseDraft]]:
    return _read(lines, CLOSE_HEADER, _parse_close)


def _read[T](  # noqa: C901 - debt from before C90 (2026-12-15)
    lines: Iterable[str], header: tuple[str, ...], parse: Callable[[list[str]], T]
) -> Iterator[RowOutcome[T]]:
    reader = csv.reader(lines, strict=True)
    try:
        first = next(reader)
    except StopIteration:
        raise InvalidItemsFile("The file is empty: the header row is required") from None
    except csv.Error:
        raise InvalidItemsFile("The header row is malformed") from None
    if tuple(cell.strip().lower() for cell in first) != header:
        raise InvalidItemsFile(f"The header must be exactly: {','.join(header)}")
    previous = reader.line_num
    while True:
        try:
            fields = next(reader)
        except StopIteration:
            return
        except csv.Error:
            yield RowOutcome(reader.line_num, error="The row is malformed CSV")
            return  # the reader's position after a malformed row is not trustworthy
        line, previous = previous + 1, reader.line_num
        if not fields:
            continue
        if previous != line or any("\n" in cell or "\r" in cell for cell in fields):
            yield RowOutcome(line, error="A cell must not contain a line break")
            continue
        if len(fields) != len(header):
            yield RowOutcome(line, error=f"The row must have exactly {len(header)} columns")
            continue
        try:
            yield RowOutcome(line, draft=parse(fields))
        except ValueError as error:
            yield RowOutcome(line, error=str(error))
