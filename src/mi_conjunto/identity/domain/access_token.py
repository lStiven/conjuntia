"""The access token: it only says who the user is, and only for 15 minutes."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Final

from mi_conjunto.shared.api import DomainError

ACCESS_TOKEN_LIFETIME: Final = timedelta(minutes=15)


class InvalidToken(DomainError):
    """Expired, tampered with, signed with another key or not a token at all."""


@dataclass(frozen=True, slots=True)
class AccessToken:
    value: str = field(repr=False)
    expires_at: datetime
