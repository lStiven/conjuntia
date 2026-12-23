"""FastAPI endpoints of account_status: a unit's outstanding items.

Every route is under `/communities/{community_id}/account-status` and needs `units.manage`
(platform administrators pass). A domain error is answered with its status and its message.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from starlette.requests import ClientDisconnect

from mi_conjunto.account_status.adapters.postgres_repositories import (
    CommunityUnits,
    PostgresItemRepository,
    PostgresUploadRepository,
)
from mi_conjunto.account_status.application.items import Items
from mi_conjunto.account_status.application.items_csv import (
    CloseReport,
    ItemsCsv,
    ItemsFileRejected,
    ItemsFileTooLarge,
)
from mi_conjunto.account_status.application.ports import (
    ItemNotFound,
    KeyReused,
    UnitNotFound,
    UploadInProgress,
)
from mi_conjunto.account_status.application.uploads import IdempotentUploads
from mi_conjunto.account_status.domain.item import (
    REASON_MAX_LENGTH,
    InvalidItem,
    ItemAlreadyClosed,
    ItemId,
    ItemKind,
    OutstandingItem,
)
from mi_conjunto.account_status.domain.items_csv import InvalidItemsFile
from mi_conjunto.communities.api import UnitId
from mi_conjunto.residents.api import (
    COMMUNITY_ACCESS_RESPONSES,
    Actor,
    CommunityAccess,
    Permission,
    names_by_account,
)
from mi_conjunto.shared.api import (
    AppClock,
    DbSession,
    ErrorResponse,
    UnprocessableResponse,
    ValidationIssue,
    body_chunks,
    decode_lines,
    local_date,
    require_csv,
)

router = APIRouter(prefix="/communities/{community_id}/account-status", tags=["account_status"])

Manage = Annotated[Actor, CommunityAccess(Permission.UNITS_MANAGE)]
Member = Annotated[Actor, CommunityAccess()]  # any member; the route decides what they see


class MarkItemRequest(BaseModel):
    kind: ItemKind
    reason: str = Field(min_length=1, max_length=REASON_MAX_LENGTH)
    # The day of the debt, typed by the administrator; absent: today in Bogotá.
    incurred_on: date | None = None


class ItemResponse(BaseModel):
    id: UUID
    unit_id: UUID
    kind: ItemKind
    reason: str
    incurred_on: date
    valid_from: datetime
    valid_until: datetime | None
    opened_by: UUID
    # The person that account has in the community; null when the platform acted or has none.
    opened_by_name: str | None
    opened_by_platform: bool
    closed_by: UUID | None
    closed_by_name: str | None
    closed_by_platform: bool


def _error(description: str) -> dict[str, object]:
    return {"model": ErrorResponse, "description": description}


def _responses(session: DbSession, items: list[OutstandingItem]) -> list[ItemResponse]:
    """The items with who opened and closed them, the names read once for the whole list. A
    route calls it before its commit, so a failed read leaves nothing written."""
    if not items:
        return []
    accounts = {i.opened_by for i in items} | {i.closed_by for i in items if i.closed_by}
    names = names_by_account(session, items[0].community_id, accounts)
    return [_response(item, names) for item in items]


def _response(item: OutstandingItem, names: dict[UUID, str]) -> ItemResponse:
    closer = None if item.closed_by is None else names.get(item.closed_by)
    return ItemResponse(
        id=item.id,
        unit_id=item.unit_id,
        kind=item.kind,
        reason=item.reason,
        incurred_on=item.incurred_on,
        valid_from=item.valid_from,
        valid_until=item.valid_until,
        opened_by=item.opened_by,
        opened_by_name=None if item.opened_by_platform else names.get(item.opened_by),
        opened_by_platform=item.opened_by_platform,
        closed_by=item.closed_by,
        closed_by_name=None if item.closed_by_platform else closer,
        closed_by_platform=item.closed_by_platform,
    )


def _items(session: DbSession, clock: AppClock) -> Items:
    return Items(PostgresItemRepository(session), CommunityUnits(session), clock)


_NOT_FOUND = {
    **COMMUNITY_ACCESS_RESPONSES,
    status.HTTP_404_NOT_FOUND: _error("Community, unit or item not found"),
}


@router.post(
    "/units/{unit_id}/items",
    status_code=status.HTTP_201_CREATED,
    responses={
        **_NOT_FOUND,
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "model": UnprocessableResponse,
            "description": "Invalid reason or date",
        },
    },
)
def mark_item(
    unit_id: UUID,
    body: MarkItemRequest,
    actor: Manage,
    session: DbSession,
    clock: AppClock,
) -> ItemResponse:
    """Records an outstanding item: from now on the unit is not in good standing."""
    try:
        item = _items(session, clock).mark(
            actor.community_id,
            UnitId(unit_id),
            kind=body.kind,
            reason=body.reason,
            incurred_on=body.incurred_on or local_date(clock.now()),
            by=actor.account_id,
            by_platform=actor.is_platform,
        )
    except UnitNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except InvalidItem as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    [response] = _responses(session, [item])
    session.commit()
    return response


@router.get("/units/{unit_id}/items", responses=_NOT_FOUND)
def list_items(
    unit_id: UUID, actor: Manage, session: DbSession, clock: AppClock
) -> list[ItemResponse]:
    """Every item of the unit, closed ones included, newest first. Not paginated: a unit has
    a handful."""
    try:
        items = _items(session, clock).of_unit(actor.community_id, UnitId(unit_id))
    except UnitNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    return _responses(session, items)


@router.post(
    "/items/{item_id}/close",
    responses={
        **_NOT_FOUND,
        status.HTTP_409_CONFLICT: _error("The item was already closed"),
    },
)
def close_item(item_id: UUID, actor: Manage, session: DbSession, clock: AppClock) -> ItemResponse:
    """Closes the item: the unit counts it up to now and no longer after. Closed once."""
    try:
        item = _items(session, clock).close(
            actor.community_id, ItemId(item_id), by=actor.account_id, by_platform=actor.is_platform
        )
    except ItemNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except ItemAlreadyClosed as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    [response] = _responses(session, [item])
    session.commit()
    return response


class StandingItemResponse(BaseModel):
    """What a resident learns about an open item: its kind and the date of the debt. Never the
    reason (free text that can name a person) and never an amount: Mi Conjunto handles no money."""

    kind: ItemKind
    incurred_on: date


class UnitStandingResponse(BaseModel):
    unit_id: UUID
    in_good_standing: bool
    open_items: list[StandingItemResponse]


# Whoever lives in or owns the unit may ask; a household member may not (decided 2026-12-08).
_RESIDENT_KINDS = frozenset({"owner", "tenant"})


@router.get(
    "/units/{unit_id}/standing",
    responses={
        **COMMUNITY_ACCESS_RESPONSES,
        status.HTTP_404_NOT_FOUND: _error("Community or unit not found"),
    },
)
def unit_standing(
    unit_id: UUID, actor: Member, session: DbSession, clock: AppClock
) -> UnitStandingResponse:
    """Whether the unit is in arrears now, for its owner or tenant (and for `units.manage`).
    Anyone else gets 403 before the unit is looked up, so the answer reveals nothing about it."""
    unit = UnitId(unit_id)
    resident = any(r.unit_id == unit and r.kind.value in _RESIDENT_KINDS for r in actor.relations)
    if not (resident or actor.has(Permission.UNITS_MANAGE)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Not allowed")
    try:
        items = _items(session, clock).of_unit(actor.community_id, unit)
    except UnitNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    now = clock.now()
    owing = [
        StandingItemResponse(kind=item.kind, incurred_on=item.incurred_on)
        for item in items
        if item.is_open_at(now)
    ]
    return UnitStandingResponse(unit_id=unit_id, in_good_standing=not owing, open_items=owing)


# --- CSV (H8): one file opens items, another closes them -----------------------------------

_CSV_BODY_OPEN: dict[str, object] = {
    "requestBody": {
        "required": True,
        "description": (
            "Header `tower,number,kind,reason,incurred_on` (UTF-8); an empty date is today."
        ),
        "content": {"text/csv": {"schema": {"type": "string", "format": "binary"}}},
    }
}
_CSV_BODY_CLOSE: dict[str, object] = {
    "requestBody": {
        "required": True,
        "description": "Header `tower,number,kind` (UTF-8); an empty kind closes every open item.",
        "content": {"text/csv": {"schema": {"type": "string", "format": "binary"}}},
    }
}


class RowErrorResponse(BaseModel):
    line: int
    message: str


class ItemsFileRejection(BaseModel):
    """A file rejected as a whole: at most 20 errors, then `truncated`."""

    message: str
    errors: list[RowErrorResponse]
    truncated: bool


class ItemsUnprocessableResponse(BaseModel):
    """422 of the CSV endpoints: FastAPI's validation issues or the rejected file."""

    detail: list[ValidationIssue] | ItemsFileRejection


class OpenReportResponse(BaseModel):
    items_opened: int


class SkippedRowResponse(BaseModel):
    line: int
    reason: str


class CloseReportResponse(BaseModel):
    items_closed: int
    skipped: list[SkippedRowResponse]


_CSV_ERRORS: dict[int | str, dict[str, object]] = {
    **_NOT_FOUND,
    status.HTTP_400_BAD_REQUEST: _error("The client disconnected mid-body"),
    status.HTTP_408_REQUEST_TIMEOUT: _error("The body took too long to arrive"),
    status.HTTP_409_CONFLICT: _error(
        "The idempotency key was used for a different file, or its first request is still running"
    ),
    status.HTTP_413_CONTENT_TOO_LARGE: _error("The file is too large (bytes or rows)"),
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: _error("The body is not text/csv in UTF-8"),
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": ItemsUnprocessableResponse,
        "description": "Invalid file or input",
    },
}


def _max_rows(request: Request) -> int:
    rows: int = request.app.state.units_csv_max_rows  # set by `create_app`
    return rows


def _csv(session: DbSession, clock: AppClock, request: Request) -> ItemsCsv:
    return ItemsCsv(
        PostgresItemRepository(session),
        CommunityUnits(session),
        clock,
        max_rows=_max_rows(request),
    )


def _rejection(message: str, errors: list[RowErrorResponse], truncated: bool) -> object:
    return ItemsFileRejection(message=message, errors=errors, truncated=truncated).model_dump()


def _csv_error(error: Exception) -> HTTPException:
    if isinstance(error, KeyReused | UploadInProgress):
        return HTTPException(status.HTTP_409_CONFLICT, detail=str(error))
    if isinstance(error, ItemsFileTooLarge):
        return HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail=str(error))
    if isinstance(error, ItemsFileRejected):
        errors = [RowErrorResponse(line=e.line, message=e.message) for e in error.errors]
        detail = _rejection(str(error), errors, error.truncated)
    elif isinstance(error, InvalidItemsFile):
        detail = _rejection(str(error), [], truncated=False)
    else:  # a client that left mid-body: nobody is listening and nothing was written
        return HTTPException(status.HTTP_400_BAD_REQUEST, detail="Client disconnected")
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


def _close_response(report: CloseReport) -> CloseReportResponse:
    return CloseReportResponse(
        items_closed=report.items_closed,
        skipped=[SkippedRowResponse(line=s.line, reason=s.reason) for s in report.skipped],
    )


IdempotencyKey = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        pattern=r"^[A-Za-z0-9_-]{1,64}$",
        description=(
            "Optional. A file sent again with the same key answers what the first one did and "
            "changes nothing (`Idempotent-Replayed: true`); the same key with another file is 409."
        ),
    ),
]
_CSV_FAILURES = (
    ItemsFileRejected,
    ItemsFileTooLarge,
    InvalidItemsFile,
    ClientDisconnect,
    KeyReused,
    UploadInProgress,
)


def _hashed_lines(request: Request, digest: hashlib._Hash) -> Iterator[str]:
    """The body as lines, hashing the bytes as they pass (the file is never held whole)."""

    def chunks() -> Iterator[bytes]:
        for chunk in body_chunks(request):
            digest.update(chunk)
            yield chunk

    return decode_lines(chunks(), InvalidItemsFile)


def _uploads(session: DbSession, clock: AppClock) -> IdempotentUploads:
    return IdempotentUploads(PostgresUploadRepository(session), clock)


@router.post(
    "/items",
    status_code=status.HTTP_201_CREATED,
    responses=_CSV_ERRORS,
    openapi_extra=_CSV_BODY_OPEN,
)
def open_items(
    request: Request,
    response: Response,
    actor: Manage,
    session: DbSession,
    clock: AppClock,
    idempotency_key: IdempotencyKey = None,
) -> OpenReportResponse:
    """Raw `text/csv` body, read as a stream: one outstanding item per row, many units at once.
    All or nothing: any unknown unit or invalid row rejects the file and records nothing."""
    require_csv(request)
    session.rollback()  # hand the connection back while the body streams in
    digest = hashlib.sha256()
    csv = _csv(session, clock, request)
    try:
        rows = csv.read_open(_hashed_lines(request, digest))
        answer, replayed = _uploads(session, clock).run(
            actor.community_id,
            idempotency_key,
            "open",
            digest.hexdigest(),
            lambda: OpenReportResponse(
                items_opened=csv.apply_open(
                    actor.community_id, rows, by=actor.account_id, by_platform=actor.is_platform
                ).items_opened
            ).model_dump(),
            by=actor.account_id,
            by_platform=actor.is_platform,
        )
        result = OpenReportResponse.model_validate(answer)
    except _CSV_FAILURES as error:
        raise _csv_error(error) from error
    if replayed:
        session.rollback()
        response.headers["Idempotent-Replayed"] = "true"
    else:
        session.commit()
    return result


@router.post("/items/close", responses=_CSV_ERRORS, openapi_extra=_CSV_BODY_CLOSE)
def close_items(
    request: Request,
    response: Response,
    actor: Manage,
    session: DbSession,
    clock: AppClock,
    idempotency_key: IdempotencyKey = None,
) -> CloseReportResponse:
    """Raw `text/csv` body: closes the open items of each listed unit (of one kind, when given).
    A unit that has nothing open is reported and skipped; an unknown unit rejects the file."""
    require_csv(request)
    session.rollback()  # hand the connection back while the body streams in
    digest = hashlib.sha256()
    csv = _csv(session, clock, request)
    try:
        rows = csv.read_close(_hashed_lines(request, digest))
        answer, replayed = _uploads(session, clock).run(
            actor.community_id,
            idempotency_key,
            "close",
            digest.hexdigest(),
            lambda: _close_response(
                csv.apply_close(
                    actor.community_id, rows, by=actor.account_id, by_platform=actor.is_platform
                )
            ).model_dump(),
            by=actor.account_id,
            by_platform=actor.is_platform,
        )
        result = CloseReportResponse.model_validate(answer)
    except _CSV_FAILURES as error:
        raise _csv_error(error) from error
    if replayed:
        session.rollback()
        response.headers["Idempotent-Replayed"] = "true"
    else:
        session.commit()
    return result
