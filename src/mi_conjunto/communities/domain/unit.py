"""A unit (unidad) of a community: its tower, number and coefficient."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Final, NewType
from uuid import UUID

from mi_conjunto.communities.domain.community import CommunityId, normalize_text
from mi_conjunto.shared.api import DomainError

UnitId = NewType("UnitId", UUID)

TOWER_MAX_LENGTH: Final = 50
NUMBER_MAX_LENGTH: Final = 50
COEFFICIENT_MAX: Final = Decimal(100)
# NUMERIC(9, 6): up to 100.000000 %, six decimals.
COEFFICIENT_DECIMALS: Final = 6


class InvalidUnit(DomainError):
    """A unit's data breaks one of its invariants."""


class UnitBusy(DomainError):
    """Another transaction held the unit's lock for longer than the lock timeout."""


@dataclass(frozen=True, slots=True)
class Unit:
    """`tower` may be empty (houses, single-block communities); `number` may not."""

    id: UnitId
    community_id: CommunityId
    tower: str
    number: str
    coefficient: Decimal
    created_at: datetime

    def __post_init__(self) -> None:
        for field, value, limit in (
            ("tower", self.tower, TOWER_MAX_LENGTH),
            ("number", self.number, NUMBER_MAX_LENGTH),
        ):
            if value != normalize_text(value):
                raise InvalidUnit(f"The {field} has extra whitespace")
            if len(value) > limit:
                raise InvalidUnit(f"The {field} is longer than {limit} characters")
        if not self.number:
            raise InvalidUnit("The number is required")
        validate_coefficient(self.coefficient)
        if self.created_at.utcoffset() != timedelta(0):
            raise InvalidUnit("created_at must be in UTC")


def validate_coefficient(coefficient: Decimal) -> None:
    """A percentage greater than 0 and at most 100, with at most six decimals."""
    if not coefficient.is_finite() or not 0 < coefficient <= COEFFICIENT_MAX:
        raise InvalidUnit("The coefficient must be greater than 0 and at most 100")
    if coefficient != coefficient.quantize(Decimal(1).scaleb(-COEFFICIENT_DECIMALS)):
        raise InvalidUnit(f"The coefficient has more than {COEFFICIENT_DECIMALS} decimals")
