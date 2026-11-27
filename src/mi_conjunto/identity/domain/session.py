"""A session: the refresh tokens that keep someone logged in beyond the 15-minute access token.

Approved 2026-11-22/23: each login opens a family of refresh tokens. Every use rotates the
token (a new one replaces it). A session ends after 7 days without use or 30 days after the
login, whichever comes first. A token already rotated still works for 30 seconds (two tabs
refreshing at once each get their own new token); used later it means it was stolen, and the
whole family is revoked.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

from mi_conjunto.identity.domain.account import AccountId

IDLE_LIFETIME: Final = timedelta(days=7)
MAX_LIFETIME: Final = timedelta(days=30)
REUSE_GRACE: Final = timedelta(seconds=30)


@dataclass(frozen=True, slots=True)
class RefreshRecord:
    """A stored refresh token (its hash lives in the adapter, never here)."""

    id: UUID
    family_id: UUID
    account_id: AccountId
    issued_at: datetime
    expires_at: datetime  # idle limit of this token, never past the family's
    family_expires_at: datetime  # 30 days after the login
    rotated_at: datetime | None = None
    revoked_at: datetime | None = None


def first_expiry(now: datetime) -> tuple[datetime, datetime]:
    """(expires_at, family_expires_at) of the token a login creates."""
    return now + IDLE_LIFETIME, now + MAX_LIFETIME


@dataclass(frozen=True, slots=True)
class Rotate:
    """Hand out a new token of the same family, valid until `expires_at`."""

    expires_at: datetime


@dataclass(frozen=True, slots=True)
class Reject:
    """Unknown, expired or revoked: answer 401 and change nothing."""


@dataclass(frozen=True, slots=True)
class RevokeFamily:
    """A rotated token used after the grace period: someone else holds the family."""


def on_refresh(record: RefreshRecord, now: datetime) -> Rotate | Reject | RevokeFamily:
    if record.revoked_at is not None or now >= record.family_expires_at:
        return Reject()
    # A rotated token is judged by its rotation before its own idle expiry (approved
    # 2026-11-23): within the grace it still refreshes, even just past that expiry (a second
    # tab); after the grace it is a stolen one, expired or not, and the family is revoked.
    if record.rotated_at is not None:
        if now - record.rotated_at > REUSE_GRACE:
            return RevokeFamily()
    elif now >= record.expires_at:
        return Reject()
    return Rotate(min(now + IDLE_LIFETIME, record.family_expires_at))
