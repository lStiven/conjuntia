"""Unit entity: pure rules, no database."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.unit import InvalidUnit, Unit, UnitId

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)


def make(
    *,
    tower: str = "A",
    number: str = "101",
    coefficient: Decimal = Decimal("0.512345"),
    created_at: datetime = NOW,
) -> Unit:
    return Unit(
        id=UnitId(uuid4()),
        community_id=CommunityId(uuid4()),
        tower=tower,
        number=number,
        coefficient=coefficient,
        created_at=created_at,
    )


def test_a_valid_unit_is_built() -> None:
    assert make().coefficient == Decimal("0.512345")


def test_tower_may_be_empty_for_houses() -> None:
    assert make(tower="").tower == ""


def test_the_full_community_is_allowed() -> None:
    assert make(coefficient=Decimal(100)).coefficient == Decimal(100)


@pytest.mark.parametrize("number", ["", " 101", "10  1", "1" * 51])
def test_bad_number_is_rejected(number: str) -> None:
    with pytest.raises(InvalidUnit):
        make(number=number)


@pytest.mark.parametrize("tower", [" A", "A  B", "T" * 51])
def test_bad_tower_is_rejected(tower: str) -> None:
    with pytest.raises(InvalidUnit):
        make(tower=tower)


@pytest.mark.parametrize(
    "coefficient",
    [
        Decimal(0),
        Decimal("-1"),
        Decimal("100.000001"),
        Decimal("0.0000001"),
        Decimal("NaN"),
        Decimal("Infinity"),
    ],
)
def test_bad_coefficient_is_rejected(coefficient: Decimal) -> None:
    with pytest.raises(InvalidUnit):
        make(coefficient=coefficient)


def test_created_at_must_be_utc() -> None:
    with pytest.raises(InvalidUnit):
        make(created_at=datetime(2026, 3, 1, tzinfo=timezone(timedelta(hours=-5))))
