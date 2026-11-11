"""NIT: the Colombian tax number of the community's legal entity (persona jurídica)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from mi_conjunto.shared.api import DomainError

# DIAN weights, applied from the rightmost digit of the number.
_WEIGHTS: Final = (3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71)
_FORMAT: Final = re.compile(r"(?P<number>\d{5,15})-(?P<check_digit>\d)")


class InvalidNit(DomainError):
    """The text is not a NIT, or its check digit does not match."""


def check_digit(number: str) -> int:
    """The DIAN check digit (dígito de verificación) of a NIT number."""
    remainder = sum(int(d) * w for d, w in zip(reversed(number), _WEIGHTS, strict=False)) % 11
    return remainder if remainder < 2 else 11 - remainder


@dataclass(frozen=True, slots=True)
class Nit:
    number: str
    check_digit: int

    def __post_init__(self) -> None:
        if not (self.number.isdigit() and 5 <= len(self.number) <= len(_WEIGHTS)):
            raise InvalidNit(f"A NIT number has 5 to {len(_WEIGHTS)} digits: {self.number!r}")
        if check_digit(self.number) != self.check_digit:
            raise InvalidNit(f"Wrong check digit for NIT {self.number}")

    @classmethod
    def parse(cls, raw: str) -> Nit:
        """Accepts the usual spellings: '900123456-7', '900.123.456-7', ' 900 123 456 - 7 '."""
        cleaned = re.sub(r"[\s.]", "", raw)
        match = _FORMAT.fullmatch(cleaned)
        if match is None:
            raise InvalidNit(f"Expected a NIT like 900123456-7, got {raw!r}")
        return cls(match["number"], int(match["check_digit"]))

    def __str__(self) -> str:
        return f"{self.number}-{self.check_digit}"
