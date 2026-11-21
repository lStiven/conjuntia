"""Reading the units CSV (H1): header `tower,number,coefficient`, one unit per row.

Pure and lazy: it consumes lines one at a time and yields one outcome per data
row, so the file is never held in memory. Messages never echo cell contents.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from mi_conjunto.communities.domain.community import normalize_text
from mi_conjunto.shared.api import DomainError

HEADER: Final = ("tower", "number", "coefficient")
# Dot decimals only: "0,5" is ambiguous with thousands separators, so it is rejected.
_COEFFICIENT: Final = re.compile(r"[0-9]+(\.[0-9]+)?")


class InvalidUnitsFile(DomainError):
    """The file as a whole is unusable (missing or wrong header, no rows)."""


@dataclass(frozen=True, slots=True)
class UnitDraft:
    tower: str
    number: str
    coefficient: Decimal


@dataclass(frozen=True, slots=True)
class RowOutcome:
    """Exactly one of `draft` and `error` is set; `line` is 1-based, the header being line 1."""

    line: int
    draft: UnitDraft | None = None
    error: str | None = None


def parse_coefficient(raw: str) -> Decimal:
    text = raw.strip()
    if "," in text:
        raise ValueError("The coefficient must use a dot as decimal separator")
    if not _COEFFICIENT.fullmatch(text):
        raise ValueError("The coefficient is not a plain decimal number")
    return Decimal(text)


def read_units(lines: Iterable[str]) -> Iterator[RowOutcome]:
    """Yield one outcome per non-blank data row; raise `InvalidUnitsFile` on a bad header."""
    reader = csv.reader(lines, strict=True)
    try:
        header = next(reader)
    except StopIteration:
        raise InvalidUnitsFile("The file is empty: the header row is required") from None
    except csv.Error:
        raise InvalidUnitsFile("The header row is malformed") from None
    if tuple(cell.strip().lower() for cell in header) != HEADER:
        raise InvalidUnitsFile("The header must be exactly: tower,number,coefficient")
    previous = reader.line_num
    while True:
        try:
            fields = next(reader)
        except StopIteration:
            return
        except csv.Error:
            yield RowOutcome(reader.line_num, error="The row is malformed CSV")
            return  # the reader's position after a malformed row is not trustworthy
        first, previous = previous + 1, reader.line_num
        if not fields:
            continue
        # A quoted cell spanning lines would otherwise reach the database altered or joined.
        if previous != first or any("\n" in cell or "\r" in cell for cell in fields):
            yield RowOutcome(first, error="A cell must not contain a line break")
            continue
        yield _read_row(first, fields)


def _read_row(line: int, fields: list[str]) -> RowOutcome:
    if len(fields) != len(HEADER):
        return RowOutcome(line, error=f"The row must have exactly {len(HEADER)} columns")
    try:
        coefficient = parse_coefficient(fields[2])
    except ValueError as error:
        return RowOutcome(line, error=str(error))
    return RowOutcome(
        line,
        draft=UnitDraft(normalize_text(fields[0]), normalize_text(fields[1]), coefficient),
    )
