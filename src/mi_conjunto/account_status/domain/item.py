"""An outstanding item (H8): something a unit owes the community, with its validity.

Mi Conjunto handles no money, so an item has no amount: only that it exists, what kind it is,
why, and over which period it counted. Validity is the half-open `[valid_from, valid_until)`
in UTC (`shared/CLAUDE.md`). The past never changes: `valid_from` is the instant the item was
recorded (not the date of the debt) and closing sets `valid_until` to now, so the answer for
any past instant is the one the system would have given then.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Final, NewType
from uuid import UUID

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import DomainError, local_date

ItemId = NewType("ItemId", UUID)

REASON_MAX_LENGTH: Final = 200
_FORBIDDEN_CATEGORIES: Final = frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})


class ItemKind(StrEnum):
    ADMINISTRATION_FEE = "administration_fee"
    FINE = "fine"
    OTHER = "other"


class InvalidItem(DomainError):
    """The data of an outstanding item breaks one of its rules."""


class ItemAlreadyClosed(DomainError):
    """The item was closed before; it is closed once."""


@dataclass(frozen=True, slots=True)
class OutstandingItem:
    id: ItemId
    community_id: CommunityId
    unit_id: UnitId
    kind: ItemKind
    reason: str
    incurred_on: date
    valid_from: datetime
    valid_until: datetime | None
    opened_by: UUID
    opened_by_platform: bool
    closed_by: UUID | None
    closed_by_platform: bool

    @classmethod
    def open(
        cls,
        *,
        id: ItemId,
        community_id: CommunityId,
        unit_id: UnitId,
        kind: ItemKind,
        reason: str,
        incurred_on: date,
        now: datetime,
        by: UUID,
        by_platform: bool = False,
    ) -> OutstandingItem:
        reason = reason.strip()
        if not reason or len(reason) > REASON_MAX_LENGTH:
            raise InvalidItem(f"The reason must have 1 to {REASON_MAX_LENGTH} characters")
        # Control and format characters only (decided 2026-12-08): a non-breaking space pasted
        # from a spreadsheet is a legitimate character of a reason.
        if any(unicodedata.category(char) in _FORBIDDEN_CATEGORIES for char in reason):
            raise InvalidItem("The reason must not contain control characters")
        if incurred_on > local_date(now):
            raise InvalidItem("The date of the item cannot be in the future")
        return cls(
            id=id,
            community_id=community_id,
            unit_id=unit_id,
            kind=kind,
            reason=reason,
            incurred_on=incurred_on,
            valid_from=now.astimezone(UTC),
            valid_until=None,
            opened_by=by,
            opened_by_platform=by_platform,
            closed_by=None,
            closed_by_platform=False,
        )

    def is_open_at(self, at: datetime) -> bool:
        """Whether the item counted at `at`: `valid_from <= at < valid_until`."""
        return self.valid_from <= at and (self.valid_until is None or at < self.valid_until)
