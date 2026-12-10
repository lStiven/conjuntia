"""FastAPI endpoints of assemblies (M11.1): convening an assembly and reading it.

`events.convene` creates one; whoever is related to a unit (or convenes) reads. A domain error
is answered with its status and message.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Final
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Response, status
from pydantic import AwareDatetime, BaseModel, Field

from mi_conjunto.assemblies.adapters.postgres_repositories import (
    CommunityCensus,
    CommunityRulesInForce,
    NotificationsNotices,
    PostgresAssemblyOpenings,
    PostgresAssemblyRepository,
)
from mi_conjunto.assemblies.application.convene import Assemblies
from mi_conjunto.assemblies.application.opening import OpenAssembly
from mi_conjunto.assemblies.application.ports import AssemblyNotFound, NoRecipients
from mi_conjunto.assemblies.domain.assembly import (
    IDEMPOTENCY_KEY_MAX_LENGTH,
    IDEMPOTENCY_KEY_MIN_LENGTH,
    LOCATION_MAX_LENGTH,
    TITLE_MAX_LENGTH,
    Assembly,
    AssemblyId,
    IdempotencyKeyReused,
    InvalidAssembly,
)
from mi_conjunto.assemblies.domain.opening import OpeningRefused
from mi_conjunto.communities.api import CommunityId, NoticeTooShort
from mi_conjunto.residents.api import (
    COMMUNITY_ACCESS_RESPONSES,
    Actor,
    CommunityAccess,
    Permission,
)
from mi_conjunto.shared.api import AppClock, DbSession, ErrorResponse, UnprocessableResponse

router = APIRouter(prefix="/communities/{community_id}/assemblies", tags=["assemblies"])

Convener = Annotated[Actor, CommunityAccess(Permission.EVENTS_CONVENE)]
Member = Annotated[Actor, CommunityAccess()]

LIST_LIMIT: Final = 100

IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=IDEMPOTENCY_KEY_MIN_LENGTH,
        max_length=IDEMPOTENCY_KEY_MAX_LENGTH,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="A unique value per convening (a UUID); repeating a request reuses it",
    ),
]


class ConveneRequest(BaseModel):
    title: str = Field(min_length=1, max_length=TITLE_MAX_LENGTH)
    location: str | None = Field(default=None, max_length=LOCATION_MAX_LENGTH)
    scheduled_at: AwareDatetime  # with its time zone: the instant of the meeting


class OpenRequest(BaseModel):
    # What the administrator checked: how many units the community has loaded.
    units_confirmed: int = Field(ge=0)


class AssemblyResponse(BaseModel):
    id: UUID
    title: str
    location: str | None
    scheduled_at: datetime
    status: str
    notice_queued_at: datetime
    whatsapp_text: str
    opened_at: datetime | None
    units_confirmed: int | None
    coefficient_total: str | None  # a percentage as text, like every coefficient in the API


def _response(assembly: Assembly) -> AssemblyResponse:
    return AssemblyResponse(
        id=assembly.id,
        title=assembly.title,
        location=assembly.location,
        scheduled_at=assembly.scheduled_at,
        status=assembly.status.value,
        notice_queued_at=assembly.notice_queued_at,
        whatsapp_text=assembly.whatsapp_text,
        opened_at=assembly.opened_at,
        units_confirmed=assembly.units_confirmed,
        coefficient_total=(
            None if assembly.coefficient_total is None else f"{assembly.coefficient_total:f}"
        ),
    )


def _may_read(actor: Actor) -> None:
    """Reading needs a person related to a unit (the approved design), or the convener: a staff
    member with no unit, such as a guard, is a member but reads nothing here."""
    if not actor.relations and not actor.has(Permission.EVENTS_CONVENE):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Not allowed in this community")


def _assemblies(session: DbSession, clock: AppClock) -> Assemblies:
    return Assemblies(
        PostgresAssemblyRepository(session),
        CommunityRulesInForce(session),
        NotificationsNotices(session, clock),
        clock,
    )


_UNPROCESSABLE: Final[dict[int | str, dict[str, object]]] = {
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": UnprocessableResponse,
        "description": "Invalid title, place or date, or less notice than the community requires",
    }
}


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={
        **COMMUNITY_ACCESS_RESPONSES,
        **_UNPROCESSABLE,
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": (
                "The community has no owners to send the notice to, or the Idempotency-Key "
                "was used for a different assembly"
            ),
        },
        status.HTTP_200_OK: {
            "model": AssemblyResponse,
            "description": "A repeat of an earlier request: the assembly already created",
        },
    },
)
def convene_assembly(
    body: ConveneRequest,
    idempotency_key: IdempotencyKey,
    actor: Convener,
    session: DbSession,
    clock: AppClock,
    response: Response,
) -> AssemblyResponse:
    """Creates the assembly and queues its notice of meeting to every owner, in this same
    transaction; the emails go out through the queue, in unit order.

    `Idempotency-Key` makes a repeat safe: the same request with the same key answers 200 with
    the assembly already created and sends nothing again; the same key for a different request
    answers 409."""
    try:
        convened = _assemblies(session, clock).convene(
            CommunityId(actor.community_id),
            actor.account_id,
            idempotency_key=idempotency_key,
            title=body.title,
            location=body.location,
            scheduled_at=body.scheduled_at,
        )
    except (InvalidAssembly, NoticeTooShort) as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    except (NoRecipients, IdempotencyKeyReused) as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    session.commit()
    if not convened.created:
        response.status_code = status.HTTP_200_OK
    return _response(convened.assembly)


@router.get("", responses={**COMMUNITY_ACCESS_RESPONSES})
def list_assemblies(
    actor: Member,
    session: DbSession,
    clock: AppClock,
    limit: Annotated[int, Query(ge=1, le=LIST_LIMIT)] = 50,
) -> list[AssemblyResponse]:
    """The community's assemblies, the latest meeting first."""
    _may_read(actor)
    found = _assemblies(session, clock).list(CommunityId(actor.community_id), limit)
    return [_response(a) for a in found]


@router.get(
    "/{assembly_id}",
    responses={
        **COMMUNITY_ACCESS_RESPONSES,
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Not found"},
    },
)
def get_assembly(
    assembly_id: UUID, actor: Member, session: DbSession, clock: AppClock
) -> AssemblyResponse:
    _may_read(actor)
    try:
        found = _assemblies(session, clock).get(
            CommunityId(actor.community_id), AssemblyId(assembly_id)
        )
    except AssemblyNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    return _response(found)


@router.post(
    "/{assembly_id}/open",
    responses={
        **COMMUNITY_ACCESS_RESPONSES,
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Not found"},
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": (
                "Not waiting to open, before the good-standing deadline, the units confirmed "
                "do not match the units loaded, or the coefficients are out of tolerance"
            ),
        },
    },
)
def open_assembly(
    assembly_id: UUID,
    body: OpenRequest,
    actor: Convener,
    session: DbSession,
    clock: AppClock,
) -> AssemblyResponse:
    """Opens the assembly: copies the community's rules, each unit's coefficient and whether it
    may vote (rule 8), once. The administrator confirms the number of units loaded; the
    coefficients must total 100 % within the community's tolerance."""
    use = OpenAssembly(
        PostgresAssemblyRepository(session),
        PostgresAssemblyOpenings(session),
        CommunityCensus(session),
        CommunityRulesInForce(session),
        clock,
    )
    try:
        opened = use(CommunityId(actor.community_id), AssemblyId(assembly_id), body.units_confirmed)
    except AssemblyNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except OpeningRefused as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    session.commit()
    return _response(opened)
