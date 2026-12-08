"""FastAPI endpoints of gatehouse (M10.1, M10.2): gates, visitor QR codes, temporary passes and
the entry check.

Residents issue and void codes for their unit (an owner or tenant, never a household member);
the gate staff (`gatehouse.operate`) create gates and validate entries. A domain error is
answered with its status and its message; a refused entry answers `{detail: {reason}}`.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Final
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from mi_conjunto.communities.api import CommunityId, UnitBusy, UnitId
from mi_conjunto.gatehouse.adapters.postgres_repositories import (
    CommunityUnits,
    PostgresGateRepository,
    PostgresPassRepository,
    PostgresQrRepository,
    ResidentsAccess,
)
from mi_conjunto.gatehouse.application.entries import (
    EntryRefused,
    GateEntries,
    PassEntries,
    QrEntries,
)
from mi_conjunto.gatehouse.application.gates import Gates
from mi_conjunto.gatehouse.application.ports import (
    GateNameTaken,
    GateNotFound,
    NotAllowedToVoid,
    QrNotFound,
    RateLimited,
    TooManyActive,
    UnitNotFound,
)
from mi_conjunto.gatehouse.application.temporary_passes import TemporaryPasses
from mi_conjunto.gatehouse.application.visitor_qrs import VisitorQrs
from mi_conjunto.gatehouse.domain.tokens import GatehouseKeys, PassTokens, QrTokens
from mi_conjunto.gatehouse.domain.visit import (
    NAME_MAX_LENGTH,
    Gate,
    GateId,
    InvalidGatehouseInput,
    PassId,
    PassView,
    QrId,
    QrView,
    Refusal,
)
from mi_conjunto.residents.api import (
    COMMUNITY_ACCESS_RESPONSES,
    Actor,
    Capability,
    CommunityAccess,
    Permission,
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
    visitor_name: str | None
    valid_on: date
    status: str
    issued_at: datetime
    voided_at: datetime | None
    # Only for the unit's owners and tenants: the token is the whole credential.
    token: str | None = Field(repr=False)


class IssuePassRequest(BaseModel):
    visitor_name: str = Field(min_length=1, max_length=NAME_MAX_LENGTH)
    # The first day, in Colombia: today or up to 7 days ahead. It lasts the community's
    # `temporary_pass_days` (1 or 2).
    first_day: date


class PassResponse(BaseModel):
    id: UUID
    unit_id: UUID
    visitor_name: str | None
    valid_from: datetime
    valid_until: datetime
    days: int
    status: str
    issued_at: datetime
    voided_at: datetime | None
    # Only for the unit's owners and tenants: the token is the whole credential.
    token: str | None = Field(repr=False)


class EntryRequest(BaseModel):
    gate_id: UUID
    token: str = Field(min_length=1, max_length=200, repr=False)
    # Typed at the gate when the person comes in; it feeds the document index.
    document: str | None = DOCUMENT_FIELD


class EntryResponse(BaseModel):
    tower: str
    number: str
    visitor_name: str | None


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


def _qr(view: QrView, tokens: QrTokens, *, show_token: bool = True) -> QrResponse:
    qr = view.qr
    return QrResponse(
        id=qr.id,
        unit_id=qr.unit_id,
        visitor_name=view.visitor_name,
        valid_on=qr.valid_on,
        status=qr.status.value,
        issued_at=qr.issued_at,
        voided_at=qr.voided_at,
        token=tokens.issue(qr.community_id, qr.id) if show_token else None,
    )


def _pass(view: PassView, tokens: PassTokens, *, show_token: bool = True) -> PassResponse:
    issued = view.temporary_pass
    return PassResponse(
        id=issued.id,
        unit_id=issued.unit_id,
        visitor_name=view.visitor_name,
        valid_from=issued.valid_from,
        valid_until=issued.valid_until,
        days=issued.days,
        status=issued.status.value,
        issued_at=issued.issued_at,
        voided_at=issued.voided_at,
        token=tokens.issue(issued.community_id, issued.id) if show_token else None,
    )


def _qrs(session: DbSession, clock: AppClock) -> VisitorQrs:
    return VisitorQrs(PostgresQrRepository(session), CommunityUnits(session), clock)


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
        view = _qrs(session, clock).issue(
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
    return _qr(view, QrTokens(keys))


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
    tokens = QrTokens(keys)
    show = actor.is_titular(unit)  # staff see the codes, never the working token
    return [
        _qr(view, tokens, show_token=show)
        for view in _qrs(session, clock).list(actor.community_id, unit)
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
        view = _qrs(session, clock).void(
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
    return _qr(view, QrTokens(keys), show_token=actor.is_titular(unit))


def _passes(session: DbSession, clock: AppClock) -> TemporaryPasses:
    return TemporaryPasses(PostgresPassRepository(session), CommunityUnits(session), clock)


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
        view = _passes(session, clock).issue(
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
    return _pass(view, PassTokens(keys))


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
    tokens = PassTokens(keys)
    show = actor.is_titular(unit)
    return [
        _pass(view, tokens, show_token=show)
        for view in _passes(session, clock).list(actor.community_id, unit)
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
        view = _passes(session, clock).void(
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
    return _pass(view, PassTokens(keys), show_token=actor.is_titular(unit))


@router.post(
    "/gate/entries",
    responses={
        **COMMUNITY_ACCESS_RESPONSES,
        status.HTTP_404_NOT_FOUND: _error("Community, gate, code or pass not found"),
        status.HTTP_409_CONFLICT: {
            "model": EntryRefusedResponse,
            "description": "Entry refused: used, void, expired, not_yet or issuer_lost_access",
        },
        **_UNPROCESSABLE,
    },
)
def validate_entry(
    body: EntryRequest,
    actor: Operate,
    session: DbSession,
    clock: AppClock,
    keys: Annotated[GatehouseKeys, Depends(gatehouse_keys)],
) -> EntryResponse:
    """Lets one person in with a visitor code (once) or a temporary pass (many times). It says
    which unit they go to."""
    gates = PostgresGateRepository(session)
    units = CommunityUnits(session)
    residency = ResidentsAccess(session)
    entries = GateEntries(
        QrEntries(PostgresQrRepository(session), gates, units, residency, keys, clock),
        PassEntries(PostgresPassRepository(session), gates, units, residency, keys, clock),
        keys,
    )
    try:
        admitted = entries.admit(
            CommunityId(actor.community_id), GateId(body.gate_id), body.token, body.document
        )
    except InvalidGatehouseInput as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    except (QrNotFound, GateNotFound) as error:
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
