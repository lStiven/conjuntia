"""Reading the two CSV files of outstanding items, with no database."""

from __future__ import annotations

from datetime import date

import pytest

from mi_conjunto.account_status.domain.item import ItemKind
from mi_conjunto.account_status.domain.items_csv import (
    CloseDraft,
    InvalidItemsFile,
    OpenDraft,
    read_close,
    read_open,
)

OPEN = "tower,number,kind,reason,incurred_on"
CLOSE = "tower,number,kind"


def test_an_opening_row_is_read_with_its_optional_date() -> None:
    rows = list(read_open([OPEN, "A, 101 ,fine,Noise,2026-02-01", ",5,other,Pending,"]))

    assert [r.draft for r in rows] == [
        OpenDraft("A", "101", ItemKind.FINE, "Noise", date(2026, 2, 1)),
        OpenDraft("", "5", ItemKind.OTHER, "Pending", None),
    ]


def test_a_closing_row_without_kind_closes_every_kind() -> None:
    rows = list(read_close([CLOSE, "A,101,", "A,102,FINE"]))

    assert [r.draft for r in rows] == [
        CloseDraft("A", "101", None),
        CloseDraft("A", "102", ItemKind.FINE),
    ]


def test_bad_rows_are_reported_by_line_and_never_echo_their_cells() -> None:
    secret = "Pedro Pérez"
    rows = list(
        read_open(
            [
                OPEN,
                f"A,1,interest,{secret},",
                f"A,2,fine,{secret},01/02/2026",
                f"A,3,fine,{secret},2026-13-40",
                "A,4,fine",
                f"A,,fine,{secret},",
                "",
                'A,5,fine,"two\nlines",',
            ]
        )
    )

    errors = [(r.line, r.error) for r in rows if r.error]
    assert [line for line, _ in errors] == [2, 3, 4, 5, 6, 8]
    assert all(secret not in (message or "") for _, message in errors)


def test_the_header_must_be_exact_and_the_file_not_empty() -> None:
    with pytest.raises(InvalidItemsFile):
        list(read_open([CLOSE, "A,1,fine"]))
    with pytest.raises(InvalidItemsFile):
        list(read_close([]))
