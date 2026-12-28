"""Attendance (M11.2): a rotating code the owner scans, or the administrator's manual entry.

The room shows a code that changes every `CODE_SECONDS`. It is an HMAC of the current time
window under a random seed kept with the assembly, so nothing is stored per code and a photo of
it stops working within about a minute (the current window and the one before are accepted,
for the time a person takes to scan). It proves a person was looking at the room's screen a
moment ago; it does not stop someone inside the room passing it on live, and the record says
how each attendance was registered so the minutes show it. Pure: no clock, no I/O.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final, NewType
from uuid import UUID

from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId, AssemblyStatus
from mi_conjunto.assemblies.domain.refusal import AssemblyReason, Refusal
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import DomainError

AttendanceId = NewType("AttendanceId", UUID)

CODE_SECONDS: Final = 30
SEED_BYTES: Final = 32


class InvalidCode(DomainError):
    """What was scanned is not a code in force: wrong input, not a refusal."""

    def __init__(self) -> None:
        super().__init__("The code is invalid or has expired: scan the one on the screen now")


class AttendanceRefused(Refusal):
    """A rule stops this attendance from being registered."""


class NotOpen(AttendanceRefused):
    reason = AssemblyReason.ASSEMBLY_NOT_OPEN

    def __init__(self) -> None:
        super().__init__("The assembly is not open")


class EntryClosed(AttendanceRefused):
    reason = AssemblyReason.ENTRY_CLOSED

    def __init__(self, minutes: int) -> None:
        super().__init__(f"Entry closed {minutes} minutes after the assembly opened")
        self.minutes = minutes


class UnitWithoutOwner(AttendanceRefused):
    reason = AssemblyReason.UNIT_WITHOUT_OWNER

    def __init__(self) -> None:
        super().__init__("The unit has no owner in force, so nobody can be registered for it")


class Method(StrEnum):
    QR = "qr"  # the owner scanned the room's code
    MANUAL = "manual"  # the administrator registered the unit


@dataclass(frozen=True, slots=True)
class Attendance:
    id: AttendanceId
    community_id: CommunityId
    assembly_id: AssemblyId
    unit_id: UnitId
    method: Method
    person_id: UUID | None  # who scanned; `None` for a manual entry
    registered_by: UUID  # the account that made the entry (the person's, or the administrator's)
    arrived_at: datetime
    representing_person_id: UUID | None = None  # the proxy holder's grantor (M11.3)


@dataclass(frozen=True, slots=True)
class Code:
    value: str
    valid_until: datetime  # when the screen should show the next one


def _window(at: datetime) -> int:
    return int(at.timestamp()) // CODE_SECONDS


def _code_of(seed: bytes, assembly_id: AssemblyId, window: int) -> str:
    digest = hmac.new(seed, f"{assembly_id}:{window}".encode(), hashlib.sha256).digest()
    return base64.b32encode(digest[:10]).decode().rstrip("=")  # 16 characters


def current_code(seed: bytes, assembly_id: AssemblyId, at: datetime) -> Code:
    window = _window(at)
    return Code(
        value=_code_of(seed, assembly_id, window),
        valid_until=datetime.fromtimestamp((window + 1) * CODE_SECONDS, tz=at.tzinfo),
    )


def code_is_valid(seed: bytes, assembly_id: AssemblyId, code: str, at: datetime) -> bool:
    """The code of this window or of the one before it."""
    window = _window(at)
    candidates = (_code_of(seed, assembly_id, w) for w in (window, window - 1))
    given = code.strip().upper().encode()  # bytes: any text compares, none can raise
    return any(hmac.compare_digest(given, candidate.encode()) for candidate in candidates)


def check_can_register(assembly: Assembly, now: datetime) -> None:
    """The assembly is open and, if the community set an entry limit when it opened, that many
    minutes have not passed since. The limit is the rule copied at opening (rule 16)."""
    if assembly.status is not AssemblyStatus.OPEN or assembly.opened_at is None:
        raise NotOpen
    limit = (assembly.rules or {}).get("assembly_entry_limit_minutes", 0)
    if isinstance(limit, int) and limit > 0 and now > assembly.opened_at + timedelta(minutes=limit):
        raise EntryClosed(limit)
