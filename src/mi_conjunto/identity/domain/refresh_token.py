"""Rules of a browser session (approved 2026-11-22, refined 2026-11-30).

A session is a family of refresh tokens: every use replaces the token with a new one. A token
lasts 7 days, and the whole family at most 30 days from login, however often it is renewed.
Presenting a token that was already replaced means it was copied: the whole family is revoked,
unless it happened within a few seconds of the replacement (two tabs refreshing at once).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, NewType
from uuid import UUID

TOKEN_LIFETIME: Final = timedelta(days=7)
FAMILY_LIFETIME: Final = timedelta(days=30)
# A token replaced less than this long ago is refused without revoking the family.
GRACE: Final = timedelta(seconds=10)

SessionId = NewType("SessionId", UUID)


def expiry(now: datetime, family_started_at: datetime) -> datetime:
    """When a token issued `now` stops working: 7 days, but never past the family's 30."""
    return min(now + TOKEN_LIFETIME, family_started_at + FAMILY_LIFETIME)


@dataclass(frozen=True, slots=True)
class StoredRefreshToken:
    """What the repository knows of a presented token."""

    id: UUID
    family_id: SessionId
    account_id: UUID
    family_started_at: datetime
    expires_at: datetime
    used_at: datetime | None
    revoked_at: datetime | None


def is_replay_within_grace(token: StoredRefreshToken, now: datetime) -> bool:
    return token.used_at is not None and now - token.used_at < GRACE
