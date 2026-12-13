"""Gates, visitors and single-entry QR codes (M10.1). Pure: no clock, no I/O.

A visitor QR code is valid for one whole day in `America/Bogota`, chosen by the resident, up to
7 days ahead and never in the past, and lets one person in once.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Final, NewType
from uuid import UUID

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import DomainError, end_of_local_day, start_of_local_day

GateId = NewType("GateId", UUID)
VisitorId = NewType("VisitorId", UUID)
QrId = NewType("QrId", UUID)
PassId = NewType("PassId", UUID)

NAME_MAX_LENGTH: Final = 100
DOCUMENT_MIN_LENGTH: Final = 4
DOCUMENT_MAX_LENGTH: Final = 20
MAX_DAYS_AHEAD: Final = 7


class InvalidGatehouseInput(DomainError):
    """A name, document or date that breaks a rule."""


class QrStatus(StrEnum):
    ACTIVE = "active"
    VOID = "void"


class Refusal(StrEnum):
    """Why an entry is refused; the gate shows it as is."""

    USED = "used"
    VOID = "void"
    EXPIRED = "expired"
    NOT_YET = "not_yet"
    ISSUER_LOST_ACCESS = "issuer_lost_access"
    NOT_INSIDE = "not_inside"  # an exit with a code that never let anyone in


def _printable(text: str) -> bool:
    """No control, surrogate or line-separator character: the notification queue and the
    database refuse them, so they are refused up front."""
    return not any(unicodedata.category(c) in {"Cc", "Cs", "Zl", "Zp"} for c in text)


def clean_name(raw: str) -> str:
    # Checked before the spaces are normalised: `split()` would turn "\n" or U+2028 into a space.
    name = " ".join(raw.split())
    if not 1 <= len(name) <= NAME_MAX_LENGTH or not _printable(raw):
        raise InvalidGatehouseInput(f"The name must have 1 to {NAME_MAX_LENGTH} characters")
    return name


def clean_document(raw: str) -> str:
    document = raw.strip().upper()
    if not (
        DOCUMENT_MIN_LENGTH <= len(document) <= DOCUMENT_MAX_LENGTH
        and document.isascii()
        and document.isalnum()
    ):
        raise InvalidGatehouseInput(
            f"The document must have {DOCUMENT_MIN_LENGTH} to {DOCUMENT_MAX_LENGTH} "
            "letters or digits"
        )
    return document


def check_valid_on(today: date, valid_on: date) -> None:
    """The chosen day: today or later, at most `MAX_DAYS_AHEAD` days ahead."""
    if valid_on < today:
        raise InvalidGatehouseInput("The day cannot be in the past")
    if valid_on > today + timedelta(days=MAX_DAYS_AHEAD):
        raise InvalidGatehouseInput(f"The day is at most {MAX_DAYS_AHEAD} days ahead")


@dataclass(frozen=True, slots=True)
class Gate:
    id: GateId
    community_id: CommunityId
    name: str

    def __post_init__(self) -> None:
        if not 1 <= len(self.name) <= NAME_MAX_LENGTH or self.name != self.name.strip():
            raise InvalidGatehouseInput(f"The name must have 1 to {NAME_MAX_LENGTH} characters")


@dataclass(frozen=True, slots=True)
class VisitQr:
    id: QrId
    community_id: CommunityId
    unit_id: UnitId
    visitor_id: VisitorId
    issued_by: UUID  # a person of the community
    valid_on: date
    status: QrStatus
    issued_at: datetime
    voided_at: datetime | None = None
    void_reason: str | None = None

    def refusal(self, now: datetime) -> Refusal | None:
        """Why this QR cannot let anyone in at `now` (used and issuer access are checked
        elsewhere: they need the database)."""
        if self.status is QrStatus.VOID:
            return Refusal.VOID
        if now < start_of_local_day(self.valid_on):
            return Refusal.NOT_YET
        if now >= end_of_local_day(self.valid_on):
            return Refusal.EXPIRED
        return None


@dataclass(frozen=True, slots=True)
class QrView:
    """A QR with the visitor's name (`None` once erased on request)."""

    qr: VisitQr
    visitor_name: str | None
    # When the visitor came in with it (the one entry a code allows); `None` while unused.
    entered_at: datetime | None = None


def pass_window(first_day: date, days: int) -> tuple[datetime, datetime]:
    """`[valid_from, valid_until)`: whole days in `America/Bogota`, from the start of
    `first_day` to the end of its `days`-th day."""
    return start_of_local_day(first_day), end_of_local_day(first_day + timedelta(days=days - 1))


@dataclass(frozen=True, slots=True)
class TemporaryPass:
    """Permission for 1 or 2 days (the community's rule) to come and go: many entries."""

    id: PassId
    community_id: CommunityId
    unit_id: UnitId
    visitor_id: VisitorId
    issued_by: UUID  # a person of the community
    valid_from: datetime
    valid_until: datetime
    days: int
    status: QrStatus
    issued_at: datetime
    voided_at: datetime | None = None
    void_reason: str | None = None

    def refusal(self, now: datetime) -> Refusal | None:
        """Why this pass cannot let anyone in at `now` (the issuer's access is checked
        elsewhere: it needs the database). It never refuses as used: it admits many entries."""
        if self.status is QrStatus.VOID:
            return Refusal.VOID
        if now < self.valid_from:
            return Refusal.NOT_YET
        if now >= self.valid_until:
            return Refusal.EXPIRED
        return None


@dataclass(frozen=True, slots=True)
class PassView:
    """A pass with the visitor's name (`None` once erased on request)."""

    temporary_pass: TemporaryPass
    visitor_name: str | None


PackageId = NewType("PackageId", UUID)
PACKAGE_DESCRIPTION_MAX_LENGTH: Final = 100


def clean_description(raw: str) -> str:
    description = " ".join(raw.split())
    if not 1 <= len(description) <= PACKAGE_DESCRIPTION_MAX_LENGTH or not _printable(raw):
        raise InvalidGatehouseInput(
            f"The description must have 1 to {PACKAGE_DESCRIPTION_MAX_LENGTH} characters"
        )
    return description


@dataclass(frozen=True, slots=True)
class Package:
    """A package left at the gate for a unit, until it is handed to a resident."""

    id: PackageId
    community_id: CommunityId
    unit_id: UnitId
    gate_id: GateId
    description: str
    received_by: UUID  # the staff account that registered it
    received_at: datetime
    delivered_at: datetime | None = None
    delivered_to: UUID | None = None  # the person who took it
    delivered_by: UUID | None = None  # the staff account that handed it over

    @property
    def is_delivered(self) -> bool:
        return self.delivered_at is not None
