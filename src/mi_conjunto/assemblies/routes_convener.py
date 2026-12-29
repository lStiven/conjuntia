"""FastAPI endpoints of what whoever convenes reads to run an assembly (`events.convene`):
`application/convener_view.py`. They write nothing."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Final
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel

from mi_conjunto.assemblies.adapters.postgres_repositories import (
    CommunityCensus,
    CommunityRulesInForce,
    PostgresAssemblyRepository,
    PostgresAttendanceRepository,
    PostgresUnitFacts,
)
from mi_conjunto.assemblies.application.convener_view import ConvenerView, NamedUnit
from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.assemblies.routes_errors import ANSWERED, conflict, http_error
from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.api import (
    COMMUNITY_ACCESS_RESPONSES,
    Actor,
    CommunityAccess,
    Permission,
)
from mi_conjunto.shared.api import AppClock, DbSession, ErrorResponse

router = APIRouter(
    prefix="/communities/{community_id}/assemblies/{assembly_id}", tags=["assemblies"]
)

Convener = Annotated[Actor, CommunityAccess(Permission.EVENTS_CONVENE)]
# Which units may not vote reveals who has outstanding items, so convening is not enough.
UnitsConvener = Annotated[
    Actor, CommunityAccess(Permission.EVENTS_CONVENE, Permission.UNITS_MANAGE)
]

_RESPONSES: Final[dict[int | str, dict[str, object]]] = {
    **COMMUNITY_ACCESS_RESPONSES,
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Not found"},
}
_ONCE_OPENED: Final = {**_RESPONSES, **conflict("The assembly has not opened, or was cancelled")}


class OpeningCheckResponse(BaseModel):
    units_loaded: int  # what the administrator confirms when opening
    coefficient_total: str
    coefficient_tolerance: str  # the total must be 100 plus or minus this
    coefficients_ok: bool
    opens_on: date  # the only day it opens, in Colombian time
    is_the_day: bool
    good_standing_deadline: datetime
    deadline_passed: bool  # some seconds after the deadline, once who may vote is final


class QuorumResponse(BaseModel):
    present_coefficient: str
    total_coefficient: str
    reached: bool  # the rule that opens a question, so a screen never computes it
    units_present: int
    units_total: int
    units_not_voting: int  # present, and counted for the quorum, but may not vote


class NamedUnitResponse(BaseModel):
    unit_id: UUID
    tower: str
    number: str


def _view(session: DbSession, clock: AppClock) -> ConvenerView:
    return ConvenerView(
        PostgresAssemblyRepository(session),
        PostgresAttendanceRepository(session),
        PostgresUnitFacts(session),
        CommunityCensus(session),
        CommunityRulesInForce(session),
        clock,
    )


def _units(units: list[NamedUnit]) -> list[NamedUnitResponse]:
    return [NamedUnitResponse(unit_id=u.unit_id, tower=u.tower, number=u.number) for u in units]


@router.get(
    "/opening-check",
    responses={**_RESPONSES, **conflict("The assembly is not waiting to open")},
)
def opening_check(
    assembly_id: UUID, actor: Convener, session: DbSession, clock: AppClock
) -> OpeningCheckResponse:
    """What opening the assembly now would find, by the same checks. It reserves nothing:
    `POST .../open` checks again."""
    try:
        check = _view(session, clock).opening_check(
            CommunityId(actor.community_id), AssemblyId(assembly_id)
        )
    except ANSWERED as error:
        raise http_error(error) from error
    return OpeningCheckResponse(
        units_loaded=check.units_loaded,
        coefficient_total=f"{check.coefficient_total:f}",
        coefficient_tolerance=f"{check.coefficient_tolerance:f}",
        coefficients_ok=check.coefficients_ok,
        opens_on=check.opens_on,
        is_the_day=check.is_the_day,
        good_standing_deadline=check.good_standing_deadline,
        deadline_passed=check.deadline_passed,
    )


@router.get("/quorum", responses=_ONCE_OPENED)
def live_quorum(
    assembly_id: UUID, actor: Convener, session: DbSession, clock: AppClock
) -> QuorumResponse:
    """The quorum with the units registered so far, to be polled. Opening a question measures
    it again."""
    try:
        quorum = _view(session, clock).quorum(
            CommunityId(actor.community_id), AssemblyId(assembly_id)
        )
    except ANSWERED as error:
        raise http_error(error) from error
    return QuorumResponse(
        present_coefficient=f"{quorum.present_coefficient:f}",
        total_coefficient=f"{quorum.total_coefficient:f}",
        reached=quorum.reached,
        units_present=quorum.units_present,
        units_total=quorum.units_total,
        units_not_voting=quorum.units_not_voting,
    )


@router.get("/attendance/not-voting", responses=_ONCE_OPENED)
def units_not_voting(
    assembly_id: UUID, actor: UnitsConvener, session: DbSession, clock: AppClock
) -> list[NamedUnitResponse]:
    """The present units that may not vote, by tower and number; never why. It also needs
    `units.manage`."""
    try:
        found = _view(session, clock).not_voting(
            CommunityId(actor.community_id), AssemblyId(assembly_id)
        )
    except ANSWERED as error:
        raise http_error(error) from error
    return _units(found)


@router.get("/units", responses=_RESPONSES)
def assembly_units(
    assembly_id: UUID, actor: Convener, session: DbSession, clock: AppClock
) -> list[NamedUnitResponse]:
    """The units to register by hand and to name in the attendance and the votes, by tower and
    number: the community's until the assembly opens, the ones it opened with afterwards."""
    try:
        found = _view(session, clock).units(
            CommunityId(actor.community_id), AssemblyId(assembly_id)
        )
    except ANSWERED as error:
        raise http_error(error) from error
    return _units(found)
