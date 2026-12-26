"""FastAPI endpoints of gatehouse (M10.1, M10.2): gates, visitor QR codes, temporary passes and
the entry check.

Residents issue and void codes for their unit (an owner or tenant, never a household member);
the gate staff (`gatehouse.operate`) create gates and validate entries. A domain error is
answered with its status and its message; a refused entry answers `{detail: {reason}}`.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from typing import Annotated, Final, Self
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from mi_conjunto.communities.api import (
    CommunityId,
    UnitBusy,
    UnitId,
    community_unit_labels,
    unit_labels,
)
from mi_conjunto.gatehouse.adapters.postgres_repositories import (
    CommunityUnits,
    NotificationsNotices,
    PostgresGateEventRepository,
    PostgresGateRepository,
    PostgresPackageRepository,
    PostgresPassRepository,
    PostgresQrRepository,
    PostgresShortCodeFailures,
    PostgresVisitorRepository,
    ResidentsAccess,
)
from mi_conjunto.gatehouse.application.entries import (
    Admitted,
    EntryRefused,
    GateEntries,
    PassEntries,
    QrEntries,
)
from mi_conjunto.gatehouse.application.erasure import ErasedVisitors
from mi_conjunto.gatehouse.application.gate_log import GateLogStore
from mi_conjunto.gatehouse.application.gate_movements import (
    GateMovements,
    Left,
    NotAResident,
)
from mi_conjunto.gatehouse.application.gates import Gates
from mi_conjunto.gatehouse.application.packages import Packages
from mi_conjunto.gatehouse.application.ports import (
    AlreadyDelivered,
    GateNameTaken,
    GateNotFound,
    NotAllowedToVoid,
    PackageNotFound,
    QrNotFound,
    RateLimited,
    TooManyActive,
    TooManyWrongCodes,
    UnitNotFound,
)
from mi_conjunto.gatehouse.application.short_codes import TypedCodes, UnitShortCodes
from mi_conjunto.gatehouse.application.temporary_passes import TemporaryPasses
from mi_conjunto.gatehouse.application.visitor_qrs import VisitorQrs
from mi_conjunto.gatehouse.domain.gate_log import EventKind, GateEvent
from mi_conjunto.gatehouse.domain.short_code import PATTERN as SHORT_CODE_PATTERN
from mi_conjunto.gatehouse.domain.short_code import ShortCodes
from mi_conjunto.gatehouse.domain.tokens import GatehouseKeys, PassTokens, QrTokens
from mi_conjunto.gatehouse.domain.visit import (
    NAME_MAX_LENGTH,
    PACKAGE_DESCRIPTION_MAX_LENGTH,
    Gate,
    GateId,
    InvalidGatehouseInput,
    Package,
    PackageId,
    PassId,
    PassView,
    QrId,
    QrView,
    Refusal,
    VisitorId,
    clean_document,
)
from mi_conjunto.residents.api import (
    COMMUNITY_ACCESS_RESPONSES,
    Actor,
    Capability,
    CommunityAccess,
    Permission,
    adults_of_unit,
    relation_started,
)
from mi_conjunto.shared.api import (
    AppClock,
    DbSession,
    ErrorResponse,
    UnprocessableResponse,
)

router = APIRouter(prefix="/communities/{community_id}", tags=["gatehouse"])

Operate = Annotated[Actor, CommunityAccess(Permission.GATEHOUSE_OPERATE)]
Member = Annotated[Actor, CommunityAccess()]  # any member; the route decides what they may do

SHORT_CODE_FIELD: Final = Field(default=None, pattern=SHORT_CODE_PATTERN, repr=False)
DOCUMENT_FIELD: Final = Field(default=None, min_length=4, max_length=20, repr=False)


def gatehouse_keys(request: Request) -> GatehouseKeys:
    keys: GatehouseKeys = request.app.state.gatehouse_keys
    return keys


class GateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=NAME_MAX_LENGTH)


class GateResponse(BaseModel):
    id: UUID
    name: str


class IssueQrRequest(BaseModel):
    visitor_name: str = Field(min_length=1, max_length=NAME_MAX_LENGTH)
    # The whole day, in Colombia: today or up to 7 days ahead.
    valid_on: date


class QrResponse(BaseModel):
    id: UUID
    unit_id: UUID
    # Opaque: what the administration passes to `POST /visitors/{visitor_id}/erase`.
    visitor_id: UUID
    visitor_name: str | None
    valid_on: date
    status: str
    issued_at: datetime
    voided_at: datetime | None
    # When the visitor came in with it; null while unused. A used code is still `active`.
    entered_at: datetime | None
    # Only for the unit's owners and tenants: the token is the whole credential.
    token: str | None = Field(repr=False)
    # The same credential to type by hand: six digits that only serve with the unit.
    short_code: str | None = Field(repr=False)


class IssuePassRequest(BaseModel):
    visitor_name: str = Field(min_length=1, max_length=NAME_MAX_LENGTH)
    # The first day, in Colombia: today or up to 7 days ahead. It lasts the community's
    # `temporary_pass_days` (1 or 2).
    first_day: date


class PassResponse(BaseModel):
    id: UUID
    unit_id: UUID
    # Opaque: what the administration passes to `POST /visitors/{visitor_id}/erase`.
    visitor_id: UUID
    visitor_name: str | None
    valid_from: datetime
    valid_until: datetime
    days: int
    status: str
    issued_at: datetime
    voided_at: datetime | None
    # Only for the unit's owners and tenants: the token is the whole credential.
    token: str | None = Field(repr=False)
    # The same credential to type by hand: six digits that only serve with the unit.
    short_code: str | None = Field(repr=False)


class EntryRequest(BaseModel):
    """Four ways in, exactly one per request:

    - `token`: a visitor code or a pass (with the `document` typed at the gate, optional);
    - `unit_id` and `short_code`: the same code or pass, typed by hand (`document` optional);
    - `unit_id` and `person_id`: a person of the unit, without authorisation;
    - `unit_id`, `visitor_name`, `document` and `authorised_by`: no code, authorised by
      intercom by a resident of the unit.
    """

    gate_id: UUID
    token: str | None = Field(default=None, min_length=1, max_length=200, repr=False)
    short_code: str | None = SHORT_CODE_FIELD
    # Typed at the gate when the person comes in; it feeds the document index.
    document: str | None = DOCUMENT_FIELD
    unit_id: UUID | None = None
    person_id: UUID | None = None
    visitor_name: str | None = Field(default=None, min_length=1, max_length=NAME_MAX_LENGTH)
    authorised_by: UUID | None = None

    @model_validator(mode="after")
    def _one_way_in(self) -> Self:
        by_token = self.token is not None
        typed = self.short_code is not None
        household = self.person_id is not None
        authorised = self.visitor_name is not None or self.authorised_by is not None
        if [by_token, typed, household, authorised].count(True) != 1:
            raise ValueError("Send a code, a person or an authorised visitor, only one of them")
        if by_token and self.unit_id is not None:
            raise ValueError("A token already names the unit")
        if not by_token and self.unit_id is None:
            raise ValueError("unit_id is required")
        if authorised and (
            self.visitor_name is None or self.document is None or self.authorised_by is None
        ):
            raise ValueError("visitor_name, document and authorised_by go together")
        if household and self.document is not None:
            raise ValueError("A person of the unit types no document")
        return self


class ExitRequest(BaseModel):
    """Four ways out, exactly one per request:

    - `token`: a visitor with their code or pass (the `document` typed is optional);
    - `unit_id` and `short_code`: the same code or pass, typed by hand (`document` optional);
    - `unit_id` and `person_id`: a person of the unit;
    - `unit_id` and `document`: a visitor who came in authorised by intercom, found by the
      unit and the document they typed.
    """

    gate_id: UUID
    token: str | None = Field(default=None, min_length=1, max_length=200, repr=False)
    short_code: str | None = SHORT_CODE_FIELD
    document: str | None = DOCUMENT_FIELD
    unit_id: UUID | None = None
    person_id: UUID | None = None

    @model_validator(mode="after")
    def _one_way_out(self) -> Self:
        given = [self.token, self.short_code, self.person_id]
        ways = sum(way is not None for way in given)
        if ways > 1:
            raise ValueError("Send a code, a person or a visitor's document, only one of them")
        if self.token is not None and self.unit_id is not None:
            raise ValueError("A token already names the unit")
        if self.token is None and self.unit_id is None:
            raise ValueError("unit_id is required")
        if self.person_id is not None and self.document is not None:
            raise ValueError("A person of the unit types no document")
        if ways == 0 and self.document is None:
            raise ValueError("Send a code, a person or a visitor's document")
        return self


class ExitResponse(BaseModel):
    tower: str
    number: str


class MovementResponse(BaseModel):
    """One entry or exit of the gate log. Opaque ids only: no name, no document."""

    event_id: UUID
    gate_id: UUID
    # The gate's name, so a resident can say where without the staff-only list of gates.
    gate_name: str
    unit_id: UUID
    kind: str
    via: str
    occurred_at: datetime


class DocumentQuery(BaseModel):
    document: str = Field(min_length=4, max_length=20, repr=False)


class EntryResponse(BaseModel):
    tower: str
    number: str
    visitor_name: str | None


MOVEMENTS_LIMIT: Final = 100


class RefusalBody(BaseModel):
    reason: Refusal


class EntryRefusedResponse(BaseModel):
    detail: RefusalBody


def _error(description: str) -> dict[str, object]:
    return {"model": ErrorResponse, "description": description}


_UNPROCESSABLE: Final[dict[int | str, dict[str, object]]] = {
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": UnprocessableResponse,
        "description": "Invalid name, document or day",
    }
}


def _gate(gate: Gate) -> GateResponse:
    return GateResponse(id=gate.id, name=gate.name)


def _entry_visible(
    session: DbSession, clock: AppClock, actor: Actor, unit: UnitId
) -> Callable[[datetime], bool]:
    """Which entry instants a caller may read on a unit's codes. It is the gate log's rule
    (technical, 2026-12-13): the staff who read movements (`gatehouse.operate`) see all, an
    owner or tenant only from the start of their own relation, anyone else none."""
    if actor.has(Permission.GATEHOUSE_OPERATE):
        return lambda _: True
    if actor.is_titular(unit) and actor.person_id is not None:
        since = relation_started(
            session, CommunityId(actor.community_id), actor.person_id, unit, clock.now()
        )
        return lambda at: since is None or at >= since
    return lambda _: False


def _qr(
    view: QrView,
    keys: GatehouseKeys,
    *,
    show_token: bool = True,
    entry_visible: Callable[[datetime], bool] = lambda _: False,
) -> QrResponse:
    qr = view.qr
    entered_at = view.entered_at if view.entered_at and entry_visible(view.entered_at) else None
    return QrResponse(
        id=qr.id,
        unit_id=qr.unit_id,
        visitor_id=qr.visitor_id,
        visitor_name=view.visitor_name,
        valid_on=qr.valid_on,
        status=qr.status.value,
        issued_at=qr.issued_at,
        voided_at=qr.voided_at,
        entered_at=entered_at,
        token=QrTokens(keys).issue(qr.community_id, qr.id) if show_token else None,
        short_code=ShortCodes(keys).of(qr.community_id, qr.id) if show_token else None,
    )


def _pass(view: PassView, keys: GatehouseKeys, *, show_token: bool = True) -> PassResponse:
    issued = view.temporary_pass
    return PassResponse(
        id=issued.id,
        unit_id=issued.unit_id,
        visitor_id=issued.visitor_id,
        visitor_name=view.visitor_name,
        valid_from=issued.valid_from,
        valid_until=issued.valid_until,
        days=issued.days,
        status=issued.status.value,
        issued_at=issued.issued_at,
        voided_at=issued.voided_at,
        token=PassTokens(keys).issue(issued.community_id, issued.id) if show_token else None,
        short_code=ShortCodes(keys).of(issued.community_id, issued.id) if show_token else None,
    )


def _short_codes(session: DbSession, keys: GatehouseKeys) -> UnitShortCodes:
    return UnitShortCodes(PostgresQrRepository(session), PostgresPassRepository(session), keys)


def _qrs(session: DbSession, clock: AppClock, keys: GatehouseKeys) -> VisitorQrs:
    return VisitorQrs(
        PostgresQrRepository(session), CommunityUnits(session), _short_codes(session, keys), clock
    )


@router.post(
    "/gates",
    status_code=status.HTTP_201_CREATED,
    responses={
        **COMMUNITY_ACCESS_RESPONSES,
        status.HTTP_409_CONFLICT: _error("A gate with that name exists"),
        **_UNPROCESSABLE,
    },
)
def create_gate(body: GateRequest, actor: Operate, session: DbSession) -> GateResponse:
    try:
        gate = Gates(PostgresGateRepository(session)).create(actor.community_id, body.name)
    except InvalidGatehouseInput as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    except GateNameTaken as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    session.commit()
    return _gate(gate)


@router.get("/gates", responses=COMMUNITY_ACCESS_RESPONSES)
def list_gates(actor: Operate, session: DbSession) -> list[GateResponse]:
    return [_gate(g) for g in Gates(PostgresGateRepository(session)).list(actor.community_id)]


_QR_ERRORS: Final[dict[int | str, dict[str, object]]] = {
    **COMMUNITY_ACCESS_RESPONSES,
    status.HTTP_404_NOT_FOUND: _error("Community, unit or code not found"),
}


@router.post(
    "/units/{unit_id}/visitor-qrs",
    status_code=status.HTTP_201_CREATED,
    responses={
        **_QR_ERRORS,
        status.HTTP_409_CONFLICT: _error("The unit has its cap of active codes, or is busy"),
        status.HTTP_429_TOO_MANY_REQUESTS: _error("Too many codes issued in the last hour"),
        **_UNPROCESSABLE,
    },
)
def issue_qr(
    unit_id: UUID,
    body: IssueQrRequest,
    request: Request,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    keys: Annotated[GatehouseKeys, Depends(gatehouse_keys)],
) -> QrResponse:
    """A visitor's single-entry code for one day. Only an owner or tenant of the unit."""
    unit = UnitId(unit_id)
    if (
        actor.person_id is None
        or not actor.is_titular(unit)
        or not actor.can(Capability.AUTHORISE_VISITORS, unit)
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, detail="Only an owner or tenant of the unit can issue codes"
        )
    address = None if request.client is None else keys.hash_address(request.client.host)
    try:
        view = _qrs(session, clock, keys).issue(
            actor.community_id, unit, actor.person_id, body.visitor_name, body.valid_on, address
        )
    except InvalidGatehouseInput as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    except UnitNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except (TooManyActive, UnitBusy) as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    except RateLimited as error:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail=str(error)) from error
    session.commit()
    return _qr(view, keys)


@router.get("/units/{unit_id}/visitor-qrs", responses=_QR_ERRORS)
def list_qrs(
    unit_id: UUID,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    keys: Annotated[GatehouseKeys, Depends(gatehouse_keys)],
) -> list[QrResponse]:
    """A unit's codes, newest day first: its owners and tenants, and `units.manage`."""
    unit = UnitId(unit_id)
    if not (actor.is_titular(unit) or actor.has(Permission.UNITS_MANAGE)):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, detail="Not allowed to see this unit's codes"
        )
    show = actor.is_titular(unit)  # staff see the codes, never the working token
    if not show:  # a titular's relation already proves the unit; staff may name any id
        _require_unit(session, CommunityId(actor.community_id), unit)
    visible = _entry_visible(session, clock, actor, unit)
    return [
        _qr(view, keys, show_token=show, entry_visible=visible)
        for view in _qrs(session, clock, keys).list(actor.community_id, unit)
    ]


@router.post("/units/{unit_id}/visitor-qrs/{qr_id}/void", responses=_QR_ERRORS)
def void_qr(
    unit_id: UUID,
    qr_id: UUID,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    keys: Annotated[GatehouseKeys, Depends(gatehouse_keys)],
) -> QrResponse:
    """Voids a code: its issuer, any owner or tenant of the unit, or `units.manage`. Voiding
    a void code answers the same."""
    unit = UnitId(unit_id)
    try:
        view = _qrs(session, clock, keys).void(
            actor.community_id,
            unit,
            QrId(qr_id),
            person_id=actor.person_id,
            is_titular=actor.is_titular(unit),
            can_manage=actor.has(Permission.UNITS_MANAGE),
        )
    except QrNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except NotAllowedToVoid as error:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(error)) from error
    session.commit()
    return _qr(
        view,
        keys,
        show_token=actor.is_titular(unit),
        entry_visible=_entry_visible(session, clock, actor, unit),
    )


def _passes(session: DbSession, clock: AppClock, keys: GatehouseKeys) -> TemporaryPasses:
    return TemporaryPasses(
        PostgresPassRepository(session), CommunityUnits(session), _short_codes(session, keys), clock
    )


@router.post(
    "/units/{unit_id}/passes",
    status_code=status.HTTP_201_CREATED,
    responses={
        **_QR_ERRORS,
        status.HTTP_409_CONFLICT: _error("The unit has its cap of active passes, or is busy"),
        status.HTTP_429_TOO_MANY_REQUESTS: _error("Too many passes issued in the last hour"),
        **_UNPROCESSABLE,
    },
)
def issue_pass(
    unit_id: UUID,
    body: IssuePassRequest,
    request: Request,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    keys: Annotated[GatehouseKeys, Depends(gatehouse_keys)],
) -> PassResponse:
    """A visitor's pass for 1 or 2 days, many entries. Only an owner or tenant of the unit."""
    unit = UnitId(unit_id)
    if (
        actor.person_id is None
        or not actor.is_titular(unit)
        or not actor.can(Capability.AUTHORISE_VISITORS, unit)
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, detail="Only an owner or tenant of the unit can issue passes"
        )
    address = None if request.client is None else keys.hash_address(request.client.host)
    try:
        view = _passes(session, clock, keys).issue(
            actor.community_id, unit, actor.person_id, body.visitor_name, body.first_day, address
        )
    except InvalidGatehouseInput as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    except UnitNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except (TooManyActive, UnitBusy) as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    except RateLimited as error:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail=str(error)) from error
    session.commit()
    return _pass(view, keys)


@router.get("/units/{unit_id}/passes", responses=_QR_ERRORS)
def list_passes(
    unit_id: UUID,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    keys: Annotated[GatehouseKeys, Depends(gatehouse_keys)],
) -> list[PassResponse]:
    """A unit's passes, newest first: its owners and tenants, and `units.manage` (who never
    see the working token)."""
    unit = UnitId(unit_id)
    if not (actor.is_titular(unit) or actor.has(Permission.UNITS_MANAGE)):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, detail="Not allowed to see this unit's passes"
        )
    show = actor.is_titular(unit)
    if not show:  # a titular's relation already proves the unit; staff may name any id
        _require_unit(session, CommunityId(actor.community_id), unit)
    return [
        _pass(view, keys, show_token=show)
        for view in _passes(session, clock, keys).list(actor.community_id, unit)
    ]


@router.post("/units/{unit_id}/passes/{pass_id}/void", responses=_QR_ERRORS)
def void_pass(
    unit_id: UUID,
    pass_id: UUID,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    keys: Annotated[GatehouseKeys, Depends(gatehouse_keys)],
) -> PassResponse:
    """Voids a pass: its issuer, any owner or tenant of the unit, or `units.manage`. Voiding
    a void pass answers the same."""
    unit = UnitId(unit_id)
    try:
        view = _passes(session, clock, keys).void(
            actor.community_id,
            unit,
            PassId(pass_id),
            person_id=actor.person_id,
            is_titular=actor.is_titular(unit),
            can_manage=actor.has(Permission.UNITS_MANAGE),
        )
    except QrNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except NotAllowedToVoid as error:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(error)) from error
    session.commit()
    return _pass(view, keys, show_token=actor.is_titular(unit))


def gate_log_store(request: Request) -> GateLogStore:
    store: GateLogStore = request.app.state.gate_log
    return store


class StaffMovementResponse(MovementResponse):
    """The gate staff's view: also the opaque visitor id, so the administration can erase a
    visitor who came in by intercom (no code or pass answer carries it). Never on the
    residents' view of their unit."""

    visitor_ref: UUID | None


def _gate_names(session: DbSession, community: CommunityId) -> dict[UUID, str]:
    return {g.id: g.name for g in PostgresGateRepository(session).list(community)}


def _movement(event: GateEvent, gate_names: dict[UUID, str]) -> MovementResponse:
    return MovementResponse(
        event_id=event.id,
        gate_id=event.gate_id,
        gate_name=gate_names[event.gate_id],
        unit_id=event.unit_id,
        kind=event.kind.value,
        via=event.via.value,
        occurred_at=event.occurred_at,
    )


def _staff_movement(event: GateEvent, gate_names: dict[UUID, str]) -> StaffMovementResponse:
    return StaffMovementResponse(
        **_movement(event, gate_names).model_dump(), visitor_ref=event.visitor_ref
    )


def _movements(
    session: DbSession,
    clock: AppClock,
    keys: GatehouseKeys,
) -> GateMovements:
    return GateMovements(
        PostgresGateRepository(session),
        CommunityUnits(session),
        ResidentsAccess(session),
        PostgresVisitorRepository(session),
        PostgresQrRepository(session),
        PostgresPassRepository(session),
        keys,
        PostgresGateEventRepository(session, clock),
        clock,
    )


_ENTRY_ERRORS: Final[dict[int | str, dict[str, object]]] = {
    **COMMUNITY_ACCESS_RESPONSES,
    status.HTTP_404_NOT_FOUND: _error("Community, gate, unit, code or pass not found"),
    status.HTTP_409_CONFLICT: {
        "model": EntryRefusedResponse,
        "description": ("Refused: used, void, expired, not_yet, issuer_lost_access or not_inside"),
    },
    status.HTTP_429_TOO_MANY_REQUESTS: _error(
        "Too many wrong short codes at this unit or by this account; `Retry-After` says how "
        "long to wait"
    ),
    **_UNPROCESSABLE,
}


def _token(
    body: EntryRequest | ExitRequest,
    actor: Actor,
    session: DbSession,
    clock: AppClock,
    keys: GatehouseKeys,
) -> str | None:
    """The code or pass the request carries, scanned or typed; `None` when it is another way."""
    if body.short_code is None or body.unit_id is None:
        return body.token
    typed = TypedCodes(
        _short_codes(session, keys),
        CommunityUnits(session),
        PostgresShortCodeFailures(session),
        clock,
    )
    try:
        token = typed.token(
            CommunityId(actor.community_id), UnitId(body.unit_id), actor.account_id, body.short_code
        )
    except UnitNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except TooManyWrongCodes as error:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(error),
            headers={"Retry-After": str(int(error.wait.total_seconds()))},
        ) from error
    if token is None:
        session.commit()  # the miss counts towards the limit even though the answer is an error
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Code not found")
    return token


@router.post("/gate/entries", responses=_ENTRY_ERRORS)
def validate_entry(
    body: EntryRequest,
    actor: Operate,
    session: DbSession,
    clock: AppClock,
    keys: Annotated[GatehouseKeys, Depends(gatehouse_keys)],
) -> EntryResponse:
    """Lets one person in: with a visitor code (once), a temporary pass (many times), as a
    person of the unit, or authorised by intercom. It says which unit they go to, and writes
    the entry to the gate log in the same transaction."""
    community = CommunityId(actor.community_id)
    gate = GateId(body.gate_id)
    events = PostgresGateEventRepository(session, clock)
    gates = PostgresGateRepository(session)
    units = CommunityUnits(session)
    residency = ResidentsAccess(session)
    token = _token(body, actor, session, clock, keys)
    try:
        if token is not None:
            entries = GateEntries(
                QrEntries(
                    PostgresQrRepository(session), gates, units, residency, keys, events, clock
                ),
                PassEntries(
                    PostgresPassRepository(session), gates, units, residency, keys, events, clock
                ),
                keys,
            )
            admitted = entries.admit(community, gate, token, body.document)
        elif body.person_id is not None and body.unit_id is not None:
            moved = _movements(session, clock, keys).household(
                community, gate, UnitId(body.unit_id), body.person_id, EventKind.ENTRY
            )
            admitted = (
                moved if isinstance(moved, Admitted) else Admitted(moved.tower, moved.number, None)
            )
        elif (
            body.unit_id is not None
            and body.visitor_name is not None
            and body.document is not None
            and body.authorised_by is not None
        ):
            admitted = _movements(session, clock, keys).authorised(
                community,
                gate,
                UnitId(body.unit_id),
                body.visitor_name,
                body.document,
                body.authorised_by,
            )
        else:  # pragma: no cover - the request model allows no other shape
            raise InvalidGatehouseInput("Unsupported entry")
    except InvalidGatehouseInput as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    except NotAResident as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    except (QrNotFound, GateNotFound, UnitNotFound) as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except EntryRefused as error:
        # A refusal wrote nothing: nothing to commit.
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail={"reason": error.reason.value}
        ) from error
    session.commit()
    return EntryResponse(
        tower=admitted.tower, number=admitted.number, visitor_name=admitted.visitor_name
    )


@router.post("/gate/exits", responses=_ENTRY_ERRORS)
def record_exit(
    body: ExitRequest,
    actor: Operate,
    session: DbSession,
    clock: AppClock,
    keys: Annotated[GatehouseKeys, Depends(gatehouse_keys)],
) -> ExitResponse:
    """Records that a visitor (with their code or pass) or a person of the unit left. A code
    in any state works: a person must always be able to leave."""
    community = CommunityId(actor.community_id)
    gate = GateId(body.gate_id)
    movements = _movements(session, clock, keys)
    token = _token(body, actor, session, clock, keys)
    try:
        if token is not None:
            left = movements.exit_with_token(community, gate, token, body.document)
        elif body.person_id is not None and body.unit_id is not None:
            moved = movements.household(
                community, gate, UnitId(body.unit_id), body.person_id, EventKind.EXIT
            )
            left = Left(moved.tower, moved.number)
        elif body.unit_id is not None and body.document is not None:
            left = movements.exit_authorised(community, gate, UnitId(body.unit_id), body.document)
        else:  # pragma: no cover - the request model allows no other shape
            raise InvalidGatehouseInput("Unsupported exit")
    except (InvalidGatehouseInput, NotAResident) as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    except (QrNotFound, GateNotFound, UnitNotFound) as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except EntryRefused as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail={"reason": error.reason.value}
        ) from error
    session.commit()
    return ExitResponse(tower=left.tower, number=left.number)


_QUERY_ERRORS: Final[dict[int | str, dict[str, object]]] = {
    **COMMUNITY_ACCESS_RESPONSES,
    **_UNPROCESSABLE,
}


def _require_unit(session: Session, community: CommunityId, unit: UnitId) -> None:
    """A unit of another community, or none, answers the same 404 as the other unit routes
    (technical, 2026-12-09, found by the e2e suite: these reads answered `200 []`)."""
    if unit not in unit_labels(session, community, [unit]):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Unit not found")


@router.get("/units/{unit_id}/movements", responses=_QUERY_ERRORS)
def unit_movements(
    unit_id: UUID,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    store: Annotated[GateLogStore, Depends(gate_log_store)],
    limit: Annotated[int, Query(ge=1, le=MOVEMENTS_LIMIT)] = 50,
) -> list[MovementResponse]:
    """A unit's entries and exits, newest first: its owners and tenants, only since their own
    relation with the unit began (author, 2026-12-09), and the gate staff, all of them."""
    unit = UnitId(unit_id)
    community = CommunityId(actor.community_id)
    since = None
    if actor.has(Permission.GATEHOUSE_OPERATE):
        _require_unit(session, community, unit)
    else:  # 403 first, like every unit route: a member never learns which ids are units
        if not actor.is_titular(unit) or actor.person_id is None:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, detail="Not allowed to see this unit's movements"
            )
        since = relation_started(session, community, actor.person_id, unit, clock.now())
    names = _gate_names(session, community)
    return [_movement(e, names) for e in store.of_unit(community, unit, limit, since)]


@router.get("/gates/{gate_id}/movements", responses=_QUERY_ERRORS)
def gate_movements(
    gate_id: UUID,
    day: date,
    actor: Operate,
    session: DbSession,
    store: Annotated[GateLogStore, Depends(gate_log_store)],
    limit: Annotated[int, Query(ge=1, le=MOVEMENTS_LIMIT)] = 50,
) -> list[StaffMovementResponse]:
    """What happened at one gate on one local day (`America/Bogota`), newest first."""
    community = CommunityId(actor.community_id)
    events = store.of_gate(community, GateId(gate_id), day, limit)
    names = _gate_names(session, community)
    return [_staff_movement(e, names) for e in events]


@router.post("/gate/movements/by-document", responses=_QUERY_ERRORS)
def movements_by_document(
    body: DocumentQuery,
    actor: Operate,
    session: DbSession,
    keys: Annotated[GatehouseKeys, Depends(gatehouse_keys)],
    store: Annotated[GateLogStore, Depends(gate_log_store)],
    limit: Annotated[int, Query(ge=1, le=MOVEMENTS_LIMIT)] = 50,
) -> list[StaffMovementResponse]:
    """A person's movements by their identity document, newest first. A `POST` so the
    document never travels in a URL. How the administration finds the visitor to erase."""
    try:
        document = clean_document(body.document)
    except InvalidGatehouseInput as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    community = CommunityId(actor.community_id)
    events = store.of_document(community, keys.hash_document(document), limit)
    names = _gate_names(session, community)
    return [_staff_movement(e, names) for e in events]


class PackageRequest(BaseModel):
    gate_id: UUID
    unit_id: UUID
    description: str = Field(min_length=1, max_length=PACKAGE_DESCRIPTION_MAX_LENGTH)


class DeliverRequest(BaseModel):
    person_id: UUID  # who took it: a person related to the package's unit


class PackageResponse(BaseModel):
    id: UUID
    unit_id: UUID
    gate_id: UUID
    description: str
    received_at: datetime
    delivered_at: datetime | None
    delivered_to: UUID | None


def _package_response(package: Package) -> PackageResponse:
    return PackageResponse(
        id=package.id,
        unit_id=package.unit_id,
        gate_id=package.gate_id,
        description=package.description,
        received_at=package.received_at,
        delivered_at=package.delivered_at,
        delivered_to=package.delivered_to,
    )


def _packages(session: DbSession, clock: AppClock) -> Packages:
    return Packages(
        PostgresPackageRepository(session),
        PostgresGateRepository(session),
        CommunityUnits(session),
        ResidentsAccess(session),
        NotificationsNotices(session, clock),
        PostgresGateEventRepository(session, clock),
        clock,
    )


_PACKAGE_ERRORS: Final[dict[int | str, dict[str, object]]] = {
    **COMMUNITY_ACCESS_RESPONSES,
    status.HTTP_404_NOT_FOUND: _error("Community, gate, unit or package not found"),
    **_UNPROCESSABLE,
}


@router.post(
    "/gate/packages",
    status_code=status.HTTP_201_CREATED,
    responses=_PACKAGE_ERRORS,
)
def receive_package(
    body: PackageRequest, actor: Operate, session: DbSession, clock: AppClock
) -> PackageResponse:
    """Registers a package left at the gate. The unit's owners and tenants are notified
    through the queue, and the arrival goes into the gate log, in this same transaction."""
    try:
        package = _packages(session, clock).receive(
            CommunityId(actor.community_id),
            GateId(body.gate_id),
            UnitId(body.unit_id),
            body.description,
            actor.account_id,
        )
    except InvalidGatehouseInput as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    except (GateNotFound, UnitNotFound) as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    session.commit()
    return _package_response(package)


@router.post(
    "/gate/packages/{package_id}/deliver",
    responses={
        **_PACKAGE_ERRORS,
        status.HTTP_409_CONFLICT: _error("The package was already delivered"),
    },
)
def deliver_package(
    package_id: UUID,
    body: DeliverRequest,
    actor: Operate,
    session: DbSession,
    clock: AppClock,
) -> PackageResponse:
    """Hands a package to a person related to its unit. Only the first delivery succeeds."""
    try:
        package = _packages(session, clock).deliver(
            CommunityId(actor.community_id),
            PackageId(package_id),
            body.person_id,
            actor.account_id,
        )
    except PackageNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except NotAResident as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    except AlreadyDelivered as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    session.commit()
    return _package_response(package)


@router.get("/gate/packages", responses=_QUERY_ERRORS)
def pending_packages(
    actor: Operate,
    session: DbSession,
    clock: AppClock,
    limit: Annotated[int, Query(ge=1, le=MOVEMENTS_LIMIT)] = 50,
) -> list[PackageResponse]:
    """What the gate still holds, oldest first."""
    found = _packages(session, clock).list_pending(CommunityId(actor.community_id), limit)
    return [_package_response(p) for p in found]


@router.get("/units/{unit_id}/packages", responses=_QUERY_ERRORS)
def unit_packages(
    unit_id: UUID,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    limit: Annotated[int, Query(ge=1, le=MOVEMENTS_LIMIT)] = 50,
) -> list[PackageResponse]:
    """A unit's packages, newest first: whoever is related to the unit, only those received
    since their own relation began (author, 2026-12-09), and the gate staff, all of them."""
    unit = UnitId(unit_id)
    community = CommunityId(actor.community_id)
    since = None
    if actor.has(Permission.GATEHOUSE_OPERATE):
        _require_unit(session, community, unit)
    else:
        if not actor.related_to(unit) or actor.person_id is None:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, detail="Not allowed to see this unit's packages"
            )
        since = relation_started(session, community, actor.person_id, unit, clock.now())
    found = _packages(session, clock).list_for_unit(community, unit, limit, since)
    return [_package_response(p) for p in found]


class GateUnitResponse(BaseModel):
    """A unit as the gate names it. No coefficient: that is `units.manage`'s."""

    id: UUID
    tower: str  # empty for a unit that belongs to no tower
    number: str


@router.get("/gate/units", responses=COMMUNITY_ACCESS_RESPONSES)
def gate_units(actor: Operate, session: DbSession) -> list[GateUnitResponse]:
    """Every unit of the community, by tower and number, for the gate staff: to pick where a
    visitor or a package goes, and to name the `unit_id` of packages and movements."""
    labels = community_unit_labels(session, CommunityId(actor.community_id))
    return [
        GateUnitResponse(id=unit, tower=tower, number=number)
        for unit, (tower, number) in labels.items()
    ]


class ResidentResponse(BaseModel):
    """A unit's adult: the id the gate types, the name it recognises and whether they may
    authorise an entry by intercom (author, 2026-12-23). Never the kind of relation."""

    person_id: UUID
    full_name: str
    can_authorise: bool


@router.get("/units/{unit_id}/residents", responses=_QUERY_ERRORS)
def unit_residents(
    unit_id: UUID, actor: Operate, session: DbSession, clock: AppClock
) -> list[ResidentResponse]:
    """The adults related to a unit, for the gate staff who must name who authorises an entry
    or takes a package. No minors, no document, no address (author, 2026-12-09)."""
    community, unit = CommunityId(actor.community_id), UnitId(unit_id)
    _require_unit(session, community, unit)
    found = adults_of_unit(session, community, unit, clock.now())
    return [
        ResidentResponse(
            person_id=adult.person_id, full_name=adult.full_name, can_authorise=adult.is_titular
        )
        for adult in found
    ]


class ErasedResponse(BaseModel):
    visitor_id: UUID
    erased_at: datetime


@router.post("/visitors/{visitor_id}/erase", responses=_PACKAGE_ERRORS)
def erase_visitor(
    visitor_id: UUID,
    actor: Annotated[Actor, CommunityAccess(Permission.UNITS_MANAGE)],
    session: DbSession,
    clock: AppClock,
) -> ErasedResponse:
    """Erases a visitor's name and document on request (the administration executes it) and
    voids their active codes and passes. The gate log is not edited: it only holds an opaque
    reference. Erasing again answers the same."""
    erased = ErasedVisitors(
        PostgresVisitorRepository(session),
        PostgresQrRepository(session),
        PostgresPassRepository(session),
        clock,
    )
    try:
        erased_at = erased.erase(CommunityId(actor.community_id), VisitorId(visitor_id))
    except QrNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    session.commit()
    return ErasedResponse(visitor_id=visitor_id, erased_at=erased_at)
