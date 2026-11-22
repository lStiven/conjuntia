"""FastAPI endpoints of communities."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from anyio import from_thread
from fastapi import APIRouter, HTTPException, Path, Request, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.requests import ClientDisconnect

from mi_conjunto.communities.adapters.csv_body import decode_lines
from mi_conjunto.communities.adapters.postgres_repository import PostgresCommunityRepository
from mi_conjunto.communities.adapters.postgres_unit_repository import PostgresUnitRepository
from mi_conjunto.communities.application.load_units import (
    CommunityNotFound,
    DuplicateUnits,
    LoadInProgress,
    LoadReport,
    LoadUnits,
    TotalAboveLimit,
    UnitsLoadRejected,
    stage_units,
)
from mi_conjunto.communities.application.register_community import (
    NitAlreadyRegistered,
    RegisterCommunity,
    RegisterCommunityCommand,
)
from mi_conjunto.communities.domain.community import Community, CommunityId, InvalidCommunity
from mi_conjunto.communities.domain.nit import InvalidNit
from mi_conjunto.communities.domain.unit import Unit, UnitId
from mi_conjunto.communities.domain.unit_csv import InvalidUnitsFile
from mi_conjunto.identity.api import PlatformAdministratorId
from mi_conjunto.shared.api import AppClock, CommunityContext, DbSession

router = APIRouter(prefix="/communities", tags=["communities"])


class RegisterCommunityRequest(BaseModel):
    name: str
    nit: str
    city: str
    address: str


class CommunityResponse(BaseModel):
    id: UUID
    name: str
    nit: str
    city: str
    address: str
    created_at: datetime


class UnitResponse(BaseModel):
    id: UUID
    tower: str
    number: str
    coefficient: Decimal
    created_at: datetime


class SkippedRowResponse(BaseModel):
    line: int
    tower: str
    number: str
    reason: str


class UnitsLoadReportResponse(BaseModel):
    units_created: int
    skipped: list[SkippedRowResponse]
    total_coefficient: Decimal


def _community_response(community: Community) -> CommunityResponse:
    return CommunityResponse(
        id=community.id,
        name=community.name,
        nit=str(community.nit),
        city=community.city,
        address=community.address,
        created_at=community.created_at,
    )


def _require_community(session: Session, community_id: UUID) -> None:
    if PostgresCommunityRepository(session).get(CommunityId(community_id)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Community not found")


@router.post("", status_code=status.HTTP_201_CREATED)
def register_community(
    body: RegisterCommunityRequest,
    _: PlatformAdministratorId,
    session: DbSession,
    clock: AppClock,
) -> CommunityResponse:
    register = RegisterCommunity(PostgresCommunityRepository(session), clock)
    try:
        community = register(
            RegisterCommunityCommand(
                name=body.name, nit=body.nit, city=body.city, address=body.address
            )
        )
    except NitAlreadyRegistered as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    except (InvalidNit, InvalidCommunity) as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    session.commit()
    return _community_response(community)


@router.get("/{community_id}")
def get_community(
    community_id: Annotated[UUID, Path()],
    _: PlatformAdministratorId,
    session: DbSession,
) -> CommunityResponse:
    community = PostgresCommunityRepository(session).get(CommunityId(community_id))
    if community is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Community not found")
    return _community_response(community)


async def _next_chunk(chunks: AsyncIterator[bytes]) -> bytes | None:
    return await anext(chunks, None)


def _body_chunks(request: Request) -> Iterator[bytes]:
    """The request body chunk by chunk, from this worker thread (the route is a sync `def`)."""
    chunks = request.stream().__aiter__()
    while (chunk := from_thread.run(_next_chunk, chunks)) is not None:
        yield chunk


@router.post(
    "/{community_id}/units",
    status_code=status.HTTP_201_CREATED,
    responses={status.HTTP_200_OK: {"description": "Every row already existed"}},
)
def load_units(
    request: Request,
    response: Response,
    _: PlatformAdministratorId,
    community_id: CommunityContext,
    session: DbSession,
    clock: AppClock,
) -> UnitsLoadReportResponse:
    """Raw `text/csv` body, read as a stream. All or nothing; see the module's CLAUDE.md.

    Existing units are skipped and reported; 201 when at least one unit was created,
    200 when every row already existed.
    """
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type != "text/csv":
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Send text/csv")
    id_ = CommunityId(community_id)
    load = LoadUnits(PostgresCommunityRepository(session), PostgresUnitRepository(session), clock)
    try:
        # Early cheap answer; repeated under the lock in phase 2. The rollbacks hand the
        # connection back so that nothing is held while the body streams in (phase 1).
        load.precheck(id_)
        session.rollback()
        with stage_units(id_, decode_lines(_body_chunks(request)), clock) as staged:
            report = load(id_, staged)
    except CommunityNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Community not found") from error
    except LoadInProgress as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    except TotalAboveLimit as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={"message": str(error), "total_coefficient": str(error.total)},
        ) from error
    except UnitsLoadRejected as error:
        code = (
            status.HTTP_409_CONFLICT
            if isinstance(error, DuplicateUnits)
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise HTTPException(
            code,
            detail={
                "message": error.message,
                "errors": [{"line": e.line, "message": e.message} for e in error.errors],
                "truncated": error.truncated,
            },
        ) from error
    except InvalidUnitsFile as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"message": str(error), "errors": [], "truncated": False},
        ) from error
    except ClientDisconnect as error:
        # Nobody is listening; nothing was locked or written yet.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Client disconnected") from error
    session.commit()
    if report.units_created == 0:
        response.status_code = status.HTTP_200_OK
    return _load_report_response(report)


def _load_report_response(report: LoadReport) -> UnitsLoadReportResponse:
    return UnitsLoadReportResponse(
        units_created=report.units_created,
        skipped=[
            SkippedRowResponse(line=s.line, tower=s.tower, number=s.number, reason=s.reason)
            for s in report.skipped
        ],
        total_coefficient=report.total_coefficient,
    )


@router.get("/{community_id}/units")
def list_units(
    _: PlatformAdministratorId,
    community_id: CommunityContext,
    session: DbSession,
) -> list[UnitResponse]:
    _require_community(session, community_id)
    units = PostgresUnitRepository(session).list(CommunityId(community_id))
    return [_unit_response(unit) for unit in units]


@router.get("/{community_id}/units/{unit_id}")
def get_unit(
    unit_id: UUID,
    _: PlatformAdministratorId,
    community_id: CommunityContext,
    session: DbSession,
) -> UnitResponse:
    _require_community(session, community_id)
    unit = PostgresUnitRepository(session).get(CommunityId(community_id), UnitId(unit_id))
    if unit is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Unit not found")
    return _unit_response(unit)


def _unit_response(unit: Unit) -> UnitResponse:
    return UnitResponse(
        id=unit.id,
        tower=unit.tower,
        number=unit.number,
        coefficient=unit.coefficient,
        created_at=unit.created_at,
    )
