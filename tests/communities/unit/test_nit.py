"""NIT parsing and the DIAN check digit."""

import pytest

from mi_conjunto.communities.domain.nit import InvalidNit, Nit, check_digit


@pytest.mark.parametrize(
    ("number", "expected"),
    [("890903938", 8), ("800197268", 4), ("899999034", 1), ("860034313", 7)],
)
def test_check_digit_matches_real_nits(number: str, expected: int) -> None:
    assert check_digit(number) == expected


@pytest.mark.parametrize("raw", ["800197268-4", "800.197.268-4", " 800 197 268 - 4 "])
def test_parse_accepts_the_usual_spellings(raw: str) -> None:
    nit = Nit.parse(raw)
    assert nit == Nit("800197268", 4)
    assert str(nit) == "800197268-4"


@pytest.mark.parametrize("raw", ["", "800197268", "800197268-", "ABC-1", "800197268-44", "1234-0"])
def test_parse_rejects_what_is_not_a_nit(raw: str) -> None:
    with pytest.raises(InvalidNit, match="Expected a NIT"):
        Nit.parse(raw)


def test_wrong_check_digit_is_rejected() -> None:
    with pytest.raises(InvalidNit, match="Wrong check digit"):
        Nit.parse("800197268-5")


def test_number_too_long_is_rejected() -> None:
    with pytest.raises(InvalidNit, match="5 to 15 digits"):
        Nit("1234567890123456", 0)
