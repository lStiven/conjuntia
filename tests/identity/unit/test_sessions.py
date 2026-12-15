"""The refresh-token rule a request cannot reach: a replay after the token's own expiry.

Rotation, the grace period, the 7 idle days, the 30 days of a login, logout and a disabled
account are checked through the API and PostgreSQL in tests/identity/integration.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.identity.domain.session import (
    IDLE_LIFETIME,
    MAX_LIFETIME,
    RefreshRecord,
    RevokeFamily,
    on_refresh,
)

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)


def test_a_rotated_token_replayed_after_its_own_expiry_still_revokes_the_family() -> None:
    issued = RefreshRecord(
        uuid4(), uuid4(), AccountId(uuid4()), NOW, NOW + IDLE_LIFETIME, NOW + MAX_LIFETIME
    )
    rotated = replace(issued, rotated_at=NOW)
    later = NOW + IDLE_LIFETIME + timedelta(days=1)  # within the family's 30 days
    assert on_refresh(rotated, later) == RevokeFamily()
