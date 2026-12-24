"""The short code typed by hand when the camera is no use (author, 2026-12-24). Pure.

Six digits derived from the id of a visitor code or pass, so nothing is stored. They are few on
purpose: they only mean something inside one unit, and wrong ones are limited.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from datetime import timedelta
from typing import Final
from uuid import UUID

from mi_conjunto.gatehouse.domain.tokens import GatehouseKeys

DIGITS: Final = 6
PATTERN: Final = rf"^[0-9]{{{DIGITS}}}$"

WINDOW: Final = timedelta(minutes=15)
MAX_FAILURES_PER_UNIT: Final = 5
MAX_FAILURES_PER_ACCOUNT: Final = 20


class ShortCodes:
    def __init__(self, keys: GatehouseKeys) -> None:
        self._key = keys.short_code

    def of(self, community_id: UUID, credential_id: UUID) -> str:
        """The six digits of a visitor code or a pass."""
        message = community_id.bytes + credential_id.bytes
        digest = hmac.new(self._key, message, hashlib.sha256).digest()
        return f"{int.from_bytes(digest) % 10**DIGITS:0{DIGITS}d}"


@dataclass(frozen=True, slots=True)
class RecentFailures:
    """Wrong codes inside the window, at the unit and by the staff account now typing."""

    by_unit: int
    by_account: int

    @property
    def blocked(self) -> bool:
        return self.by_unit >= MAX_FAILURES_PER_UNIT or self.by_account >= MAX_FAILURES_PER_ACCOUNT
