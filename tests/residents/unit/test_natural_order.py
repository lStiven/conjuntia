from mi_conjunto.residents.api import _natural  # pyright: ignore[reportPrivateUsage]


def test_numbers_are_ordered_by_value() -> None:
    assert sorted(["10", "2", "A"], key=_natural) == ["2", "10", "A"]


def test_a_superscript_digit_is_text_and_does_not_raise() -> None:
    assert sorted(["2", "²", "10"], key=_natural) == ["2", "10", "²"]
