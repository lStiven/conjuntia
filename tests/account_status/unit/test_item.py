"""The rules of an outstanding item, with no database."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from mi_conjunto.account_status.domain.item import (
    REASON_MAX_LENGTH,
    InvalidItem,
    ItemId,
    ItemKind,
    OutstandingItem,
)
from mi_conjunto.communities.api import CommunityId, UnitId

# 10:00 in Bogotá on 2 March 2026.
NOW = datetime(2026, 3, 2, 15, tzinfo=UTC)
WHO = uuid4()


def open_item(**over: object) -> OutstandingItem:
    values: dict[str, object] = {
        "id": ItemId(uuid4()),
        "community_id": CommunityId(uuid4()),
        "unit_id": UnitId(uuid4()),
        "kind": ItemKind.FINE,
        "reason": "Noise after midnight",
        "incurred_on": date(2026, 3, 1),
        "now": NOW,
        "by": WHO,
    }
    return OutstandingItem.open(**{**values, **over})  # pyright: ignore[reportArgumentType]


def test_an_item_counts_from_the_instant_it_is_recorded_not_from_the_date_of_the_debt() -> None:
    item = open_item(incurred_on=date(2025, 1, 1))

    assert item.valid_from == NOW
    assert item.valid_until is None
    assert not item.is_open_at(NOW - timedelta(days=30))
    assert item.is_open_at(NOW)
    assert item.is_open_at(NOW + timedelta(days=365))


def test_the_reason_is_trimmed_and_must_say_something() -> None:
    assert open_item(reason="  Late fee  ").reason == "Late fee"
    assert open_item(reason="Cuota\xa0marzo").reason == "Cuota\xa0marzo"
    for bad in (
        "",
        "   ",
        "x" * (REASON_MAX_LENGTH + 1),
        "two\nlines",
        "nul\x00",
        "zero\u200bwidth",
    ):
        with pytest.raises(InvalidItem):
            open_item(reason=bad)


def test_the_date_of_the_debt_is_never_in_the_future_in_bogota() -> None:
    # 23:30 on 2 March in Bogotá is already 3 March in UTC.
    late = datetime(2026, 3, 3, 4, 30, tzinfo=UTC)

    assert open_item(now=late, incurred_on=date(2026, 3, 2)).incurred_on == date(2026, 3, 2)
    with pytest.raises(InvalidItem):
        open_item(now=late, incurred_on=date(2026, 3, 3))
