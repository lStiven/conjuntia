"""The rules of an outstanding item, with no database.

The reason, the instant an item counts from and the refusals through the API are checked
in tests/account_status/integration.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from mi_conjunto.account_status.domain.item import (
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


def test_the_date_of_the_debt_is_never_in_the_future_in_bogota() -> None:
    # 23:30 on 2 March in Bogotá is already 3 March in UTC.
    late = datetime(2026, 3, 3, 4, 30, tzinfo=UTC)

    assert open_item(now=late, incurred_on=date(2026, 3, 2)).incurred_on == date(2026, 3, 2)
    with pytest.raises(InvalidItem):
        open_item(now=late, incurred_on=date(2026, 3, 3))
