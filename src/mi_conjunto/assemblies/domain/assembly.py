"""An assembly and its notice of meeting (M11.1). Pure: no clock, no I/O.

An assembly is convened for an instant at least the community's `min_notice_days` after now
(15 by default; `communities.api.check_notice_period`). Its texts are fixed Spanish, the date
and time in Colombian time (author, 2026-12-09): the email, and the shorter message for the
WhatsApp channel, which is generated and stored but not sent yet.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final, NewType
from uuid import UUID

from mi_conjunto.assemblies.domain.refusal import AssemblyReason, Refusal
from mi_conjunto.communities.api import CommunityId, CommunityRules, check_notice_period
from mi_conjunto.shared.api import LOCAL_ZONE, DomainError, local_date

AssemblyId = NewType("AssemblyId", UUID)

# The notice's subject is "Convocatoria a asamblea: " + title and `notifications` accepts 200.
TITLE_MAX_LENGTH: Final = 150
LOCATION_MAX_LENGTH: Final = 200
IDEMPOTENCY_KEY_MIN_LENGTH: Final = 8
IDEMPOTENCY_KEY_MAX_LENGTH: Final = 64
# No meeting is convened further ahead than this: a technical ceiling so a request cannot reach a
# date that cannot be written in local time (the author has stated no maximum).
MAX_SCHEDULE_AHEAD: Final = timedelta(days=5 * 366)

_MONTHS: Final = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


class InvalidAssembly(DomainError):
    """A title, place or date that breaks a rule."""


class IdempotencyKeyReused(Refusal):
    """The key was used before for a different meeting."""

    reason = AssemblyReason.IDEMPOTENCY_KEY_REUSED

    def __init__(self) -> None:
        super().__init__("This Idempotency-Key was already used for a different assembly")


class AssemblyStatus(StrEnum):
    CONVENED = "convened"
    OPEN = "open"
    CLOSED = "closed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class Assembly:
    id: AssemblyId
    community_id: CommunityId
    title: str
    location: str | None
    scheduled_at: datetime
    status: AssemblyStatus
    convened_by: UUID
    created_at: datetime
    notice_queued_at: datetime
    whatsapp_text: str
    # The client's key for this convening: repeating the request returns this assembly instead
    # of creating another one. `None` only for rows older than the key.
    idempotency_key: str | None = None
    # Written once, when the assembly opens (M11.2).
    opened_at: datetime | None = None
    units_confirmed: int | None = None
    coefficient_total: Decimal | None = None
    rules: Mapping[str, object] | None = None  # the community's rules when it opened
    attendance_seed: bytes | None = field(default=None, repr=False)  # signs the rotating code
    closed_at: datetime | None = None  # written once, when it closes (M11.5)


@dataclass(frozen=True, slots=True)
class NoticeTexts:
    subject: str
    body: str
    whatsapp: str


def _clean(text: str, field: str, limit: int) -> str:
    cleaned = " ".join(text.split())
    if not cleaned or len(cleaned) > limit or any(not c.isprintable() for c in cleaned):
        raise InvalidAssembly(f"The {field} must have 1 to {limit} printable characters")
    return cleaned


def clean_title(title: str) -> str:
    return _clean(title, "title", TITLE_MAX_LENGTH)


def clean_location(location: str | None) -> str | None:
    if location is None or not location.strip():
        return None
    return _clean(location, "place", LOCATION_MAX_LENGTH)


def local_text(instant: datetime) -> str:
    """ "10 de diciembre de 2026, 7:00 p. m." in Colombian time."""
    local = instant.astimezone(LOCAL_ZONE)
    hour = local.hour % 12 or 12
    suffix = "a. m." if local.hour < 12 else "p. m."
    month = _MONTHS[local.month - 1]
    return f"{local.day} de {month} de {local.year}, {hour}:{local.minute:02d} {suffix}"


def notice_texts(
    title: str, location: str | None, scheduled_at: datetime, now: datetime
) -> NoticeTexts:
    when = local_text(scheduled_at)
    days = (local_date(scheduled_at) - local_date(now)).days
    where = f"\nLugar: {location}" if location else ""
    body = (
        f"Se convoca a asamblea: {title}.\n\n"
        f"Fecha y hora: {when}.{where}\n\n"
        f"Esta convocatoria se envía con {days} días de anticipación."
    )
    short_where = f", {location}" if location else ""
    whatsapp = f"Asamblea: {title}. {when}{short_where}. Convocada con {days} días de aviso."
    return NoticeTexts(subject=f"Convocatoria a asamblea: {title}", body=body, whatsapp=whatsapp)


def same_request(
    assembly: Assembly,
    *,
    title: str,
    location: str | None,
    scheduled_at: datetime,
    convened_by: UUID,
) -> bool:
    """Whether a repeated request asks for what this assembly already is: the same cleaned
    title and place, the same instant and the same convener."""
    return (
        assembly.title == clean_title(title)
        and assembly.location == clean_location(location)
        and assembly.scheduled_at == scheduled_at
        and assembly.convened_by == convened_by
    )


def convene(
    *,
    assembly_id: AssemblyId,
    community_id: CommunityId,
    title: str,
    location: str | None,
    scheduled_at: datetime,
    convened_by: UUID,
    idempotency_key: str,
    rules: CommunityRules,
    now: datetime,
) -> tuple[Assembly, NoticeTexts]:
    title = clean_title(title)
    place = clean_location(location)
    if scheduled_at.utcoffset() is None:
        raise InvalidAssembly("The date needs a time zone")
    if scheduled_at > now + MAX_SCHEDULE_AHEAD:
        raise InvalidAssembly("An assembly cannot be convened more than 5 years ahead")
    check_notice_period(now, scheduled_at, rules)
    texts = notice_texts(title, place, scheduled_at, now)
    assembly = Assembly(
        id=assembly_id,
        community_id=community_id,
        title=title,
        location=place,
        scheduled_at=scheduled_at,
        status=AssemblyStatus.CONVENED,
        convened_by=convened_by,
        created_at=now,
        notice_queued_at=now,
        whatsapp_text=texts.whatsapp,
        idempotency_key=idempotency_key,
    )
    return assembly, texts
