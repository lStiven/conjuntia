"""Reading the units CSV and decoding a chunked body: pure, no database."""

from __future__ import annotations

from decimal import Decimal

import pytest

from mi_conjunto.communities.adapters.csv_body import MAX_LINE_LENGTH, decode_lines
from mi_conjunto.communities.application.load_units import InvalidUnitsLoad
from mi_conjunto.communities.domain.unit_csv import InvalidUnitsFile, read_units

HEADER = "tower,number,coefficient"


def test_rows_come_with_their_line_number_and_normalized_text() -> None:
    outcomes = list(read_units([HEADER, " A , 101 ,0.571429", "", "B,202,1"]))
    assert [o.line for o in outcomes] == [2, 4]
    first = outcomes[0].draft
    assert first is not None
    assert (first.tower, first.number, first.coefficient) == ("A", "101", Decimal("0.571429"))
    assert outcomes[1].draft is not None
    assert outcomes[1].draft.tower == "B"


def test_an_empty_tower_is_allowed() -> None:
    (outcome,) = read_units([HEADER, ",101,1"])
    assert outcome.draft is not None
    assert outcome.draft.tower == ""


@pytest.mark.parametrize("raw", ["0,5", "1e2", "-1", "abc", "", ".5", "1.", "1.2.3", "٣"])
def test_coefficients_other_than_dot_decimals_are_row_errors(raw: str) -> None:
    (outcome,) = read_units([HEADER, f"A,1,{raw}"])
    assert outcome.draft is None
    assert outcome.error
    assert raw not in (outcome.error or "") or raw == ""


def test_comma_decimals_have_a_clear_message() -> None:
    (outcome,) = read_units([HEADER, 'A,1,"0,5"'])
    assert outcome.error == "The coefficient must use a dot as decimal separator"


def test_wrong_column_count_is_a_row_error() -> None:
    outcomes = list(read_units([HEADER, "A,1", "A,1,1,9"]))
    assert [o.error is not None for o in outcomes] == [True, True]


@pytest.mark.parametrize(
    "lines",
    [[], ["number,tower,coefficient"], ["tower,number"], ["tower,number,coefficient,x"]],
)
def test_a_missing_or_wrong_header_rejects_the_file(lines: list[str]) -> None:
    with pytest.raises(InvalidUnitsFile):
        list(read_units(lines))


def test_header_is_case_insensitive() -> None:
    assert len(list(read_units(["Tower, NUMBER ,Coefficient", "A,1,1"]))) == 1


def test_a_malformed_row_stops_the_reading() -> None:
    outcomes = list(read_units([HEADER, 'A,"1,1', "B,2,1"]))
    assert outcomes[-1].error == "The row is malformed CSV"


def test_a_malformed_header_rejects_the_file() -> None:
    with pytest.raises(InvalidUnitsFile):
        list(read_units(['tower,"number,coefficient']))


def test_decode_splits_lines_across_chunks_and_multibyte_characters() -> None:
    data = "tower,number,coefficient\r\nÁ,1,1\r\nB,2,2".encode()
    chunks = [data[i : i + 3] for i in range(0, len(data), 3)]
    assert list(decode_lines(chunks)) == [HEADER, "Á,1,1", "B,2,2"]


def test_decode_ignores_a_leading_bom() -> None:
    assert list(decode_lines([b"\xef\xbb\xbf", b"a,b\n"])) == ["a,b"]


def test_decode_is_lazy() -> None:
    def chunks() -> object:
        yield b"first\n"
        raise AssertionError("read too far")

    lines = decode_lines(chunks())  # type: ignore[arg-type]  # deliberately a bare generator
    assert next(lines) == "first"


def test_invalid_utf8_is_rejected() -> None:
    with pytest.raises(InvalidUnitsLoad):
        list(decode_lines([b"\xff\xfe\n"]))
    with pytest.raises(InvalidUnitsLoad):
        list(decode_lines([b"abc\xc3"]))


def test_a_line_without_breaks_cannot_grow_forever() -> None:
    with pytest.raises(InvalidUnitsLoad):
        list(decode_lines([b"a" * (MAX_LINE_LENGTH + 1)]))
    with pytest.raises(InvalidUnitsLoad):
        list(decode_lines([b"a" * (MAX_LINE_LENGTH + 1) + b"\n"]))


def test_a_quoted_cell_spanning_lines_is_a_row_error_not_a_joined_value() -> None:
    outcomes = list(read_units([HEADER, '"A', 'B",1,50', "C,2,50"]))
    assert [(o.line, o.error, o.draft is None) for o in outcomes] == [
        (2, "A cell must not contain a line break", True),
        (4, None, False),
    ]


def test_a_carriage_return_inside_a_quoted_cell_is_a_row_error() -> None:
    (outcome,) = read_units([HEADER, '"A\rB",1,50'])
    assert outcome.error == "A cell must not contain a line break"


def test_a_nul_character_is_refused_whatever_module_reads_the_file() -> None:
    with pytest.raises(InvalidUnitsLoad):
        list(decode_lines([b"A\x00,1,1\n"]))
