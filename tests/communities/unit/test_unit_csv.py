"""Reading the units CSV and decoding a chunked body: pure, no database."""

from __future__ import annotations

import pytest

from mi_conjunto.communities.adapters.csv_body import decode_lines
from mi_conjunto.communities.domain.unit_csv import InvalidUnitsFile, read_units

HEADER = "tower,number,coefficient"


def test_a_malformed_row_stops_the_reading() -> None:
    outcomes = list(read_units([HEADER, 'A,"1,1', "B,2,1"]))
    assert outcomes[-1].error == "The row is malformed CSV"


def test_a_malformed_header_rejects_the_file() -> None:
    with pytest.raises(InvalidUnitsFile):
        list(read_units(['tower,"number,coefficient']))


def test_decode_ignores_a_leading_bom() -> None:
    assert list(decode_lines([b"\xef\xbb\xbf", b"a,b\n"])) == ["a,b"]
