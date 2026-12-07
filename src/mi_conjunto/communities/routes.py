"""FastAPI endpoints of communities."""

from __future__ import annotations

from collections.abc import AsyncIterator, Generator, Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from anyio import from_thread
from fastapi import APIRouter, HTTPException, Path, Request, Response, status
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    model_validator,
)
from sqlalchemy.orm import Session
from starlette.requests import ClientDisconnect

from mi_conjunto.communities.adapters.csv_body import decode_lines
from mi_conjunto.communities.adapters.postgres_coefficient_change_repository import (
    PostgresCoefficientChangeRepository,
)
from mi_conjunto.communities.adapters.postgres_repository import PostgresCommunityRepository
from mi_conjunto.communities.adapters.postgres_rules_repository import (
    PostgresRuleChangeRepository,
    PostgresRulesRepository,
)
from mi_conjunto.communities.adapters.postgres_unit_repository import PostgresUnitRepository
from mi_conjunto.communities.application.change_rules import (
    ChangeRules,
    RulesChangeInProgress,
    ToleranceBelowTotal,
)
from mi_conjunto.communities.application.load_units import (
    COEFFICIENT_SCALE,
    CommunityNotFound,
    DuplicateUnits,
    LoadInProgress,
    LoadReport,
    LoadUnits,
    TotalAboveLimit,
    UnitsFileTooLarge,
    UnitsLoadRejected,
    stage_units,
)
from mi_conjunto.communities.application.register_community import (
    NitAlreadyRegistered,
    RegisterCommunity,
    RegisterCommunityCommand,
)
from mi_conjunto.communities.application.update_coefficients import (
    CoefficientsUpdateReport,
    UnitNotFound,
    UpdateCoefficients,
    UpdateUnitCoefficient,
)
from mi_conjunto.communities.domain.community import Community, CommunityId, InvalidCommunity
from mi_conjunto.communities.domain.nit import InvalidNit
from mi_conjunto.communities.domain.rules import (
    CommunityRules,
    InvalidRules,
    LotteryFrequency,
    RuleName,
    RuleValue,
    parse_tolerance,
)
from mi_conjunto.communities.domain.unit import InvalidUnit, Unit, UnitId
from mi_conjunto.communities.domain.unit_csv import InvalidUnitsFile, parse_coefficient
from mi_conjunto.identity.api import PLATFORM_ADMINISTRATOR_RESPONSES, PlatformAdministratorId
from mi_conjunto.shared.api import (
    COMMUNITY_GUARD_RESPONSES,
    AppClock,
    Caller,
    DbSession,
    ErrorResponse,
    UnprocessableResponse,
    ValidationIssue,
    community_guard,
)

# Registering a community is for platform administrators; every other endpoint asks for a
# community permission through the guard `main.py` wires (platform administrators pass too).
UNITS_MANAGE = "units.manage"
CONFIGURE = "community.configure"
# `POST /communities` is the platform's and answers no membership 404, so only the routes under
# a community carry the guard's answers.
platform_router = APIRouter(prefix="/communities", tags=["communities"])
router = APIRouter(prefix="/communities", tags=["communities"], responses=COMMUNITY_GUARD_RESPONSES)


class RowErrorResponse(BaseModel):
    line: int
    message: str


class UnitsFileRejection(BaseModel):
    """A units CSV rejected as a whole: at most 20 errors, then `truncated`."""

    message: str
    errors: list[RowErrorResponse]
    truncated: bool


class TotalAboveLimitRejection(BaseModel):
    """The community's coefficients would total more than 100 %."""

    message: str
    total_coefficient: str


class UnitsConflictResponse(BaseModel):
    """409 of the units CSV endpoints: the community lock is held (text), the total would
    exceed 100 %, or the same tower and number appear twice in the file."""

    detail: str | TotalAboveLimitRejection | UnitsFileRejection


class UnitsUnprocessableResponse(BaseModel):
    """422 of the units CSV endpoints: FastAPI's validation issues or the rejected file."""

    detail: list[ValidationIssue] | UnitsFileRejection


class CoefficientConflictResponse(BaseModel):
    """409 of a single unit's update: the community lock is held, or the total would exceed
    100 %."""

    detail: str | TotalAboveLimitRejection


def _error(description: str, model: type[BaseModel] = ErrorResponse) -> dict[str, object]:
    return {"model": model, "description": description}


_Responses = dict[int | str, dict[str, object]]

_NOT_FOUND: _Responses = {status.HTTP_404_NOT_FOUND: _error("Community not found")}
_UNIT_NOT_FOUND: _Responses = {
    status.HTTP_404_NOT_FOUND: _error("Community not found, or unit not found in it")
}
_UNPROCESSABLE: _Responses = {
    status.HTTP_422_UNPROCESSABLE_CONTENT: _error("Invalid input", UnprocessableResponse)
}
# The units CSV is read as a raw stream (never a typed parameter, so it is never loaded whole
# into memory); this declares it in the contract so the generated client takes the file.
_UNITS_CSV_BODY: dict[str, object] = {
    "requestBody": {
        "required": True,
        "description": "Header `tower,number,coefficient`, one unit per row (UTF-8).",
        "content": {"text/csv": {"schema": {"type": "string", "format": "binary"}}},
    }
}
# Answered by the request-limits middleware before the route runs, for every route with a body.
_BODY_LIMITS: _Responses = {
    status.HTTP_408_REQUEST_TIMEOUT: _error("The body took too long to arrive"),
    status.HTTP_413_CONTENT_TOO_LARGE: _error("The body is too large"),
}
_UNITS_CSV_ERRORS: _Responses = {
    **_NOT_FOUND,
    status.HTTP_408_REQUEST_TIMEOUT: _error("The body took too long to arrive"),
    status.HTTP_400_BAD_REQUEST: _error("The client disconnected mid-body"),
    status.HTTP_409_CONFLICT: _error("Conflict with the community's state", UnitsConflictResponse),
    status.HTTP_413_CONTENT_TOO_LARGE: _error("The file is too large (bytes or rows)"),
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: _error("The body is not text/csv in UTF-8"),
    status.HTTP_422_UNPROCESSABLE_CONTENT: _error(
        "Invalid file or input", UnitsUnprocessableResponse
    ),
}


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


class CoefficientRequest(BaseModel):
    # "100.000000" is 10 characters; longer strings are rejected before parsing.
    coefficient: str = Field(max_length=20)


class UnchangedRowResponse(BaseModel):
    line: int
    tower: str
    number: str


class CoefficientsUpdateResponse(BaseModel):
    units_updated: int
    unchanged: list[UnchangedRowResponse]
    total_coefficient: Decimal


class UnitCoefficientResponse(BaseModel):
    unit: UnitResponse
    changed: bool
    total_coefficient: Decimal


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


@platform_router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={
        **PLATFORM_ADMINISTRATOR_RESPONSES,
        status.HTTP_409_CONFLICT: _error("The NIT is already registered"),
        **_BODY_LIMITS,
        **_UNPROCESSABLE,
    },
)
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


@router.get("/{community_id}", responses=_NOT_FOUND)
def get_community(
    community_id: Annotated[UUID, Path()],
    _: Annotated[Caller, community_guard(None)],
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


def _require_csv(request: Request) -> None:
    """`text/csv`, with no charset or `charset=utf-8` (approved 2026-11-22): a body announced
    in another charset (Excel on Windows exports windows-1252) is rejected before it is read,
    instead of failing later as invalid UTF-8 or loading a pure-ASCII file by luck."""
    media_type, *parameters = request.headers.get("content-type", "").split(";")
    charsets = [
        value.strip().strip('"').lower()
        for name, _, value in (parameter.partition("=") for parameter in parameters)
        if name.strip().lower() == "charset"
    ]
    if media_type.strip().lower() != "text/csv" or any(c != "utf-8" for c in charsets):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Send text/csv in UTF-8")


def _total_above_limit(error: TotalAboveLimit) -> HTTPException:
    rejection = TotalAboveLimitRejection(message=str(error), total_coefficient=str(error.total))
    return HTTPException(status.HTTP_409_CONFLICT, detail=rejection.model_dump())


def _rejected_file(message: str, errors: list[RowErrorResponse], truncated: bool) -> object:
    return UnitsFileRejection(message=message, errors=errors, truncated=truncated).model_dump()


def _max_rows(request: Request) -> int:
    rows: int = request.app.state.units_csv_max_rows  # set by `create_app`
    return rows


@contextmanager
def _units_csv_errors() -> Generator[None]:
    """The answers shared by every units CSV endpoint (see the module's CLAUDE.md)."""
    try:
        yield
    except CommunityNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Community not found") from error
    except LoadInProgress as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    except UnitsFileTooLarge as error:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail=str(error)) from error
    except TotalAboveLimit as error:
        raise _total_above_limit(error) from error
    except UnitsLoadRejected as error:
        code = (
            status.HTTP_409_CONFLICT
            if isinstance(error, DuplicateUnits)
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        errors = [RowErrorResponse(line=e.line, message=e.message) for e in error.errors]
        raise HTTPException(
            code, detail=_rejected_file(error.message, errors, error.truncated)
        ) from error
    except InvalidUnitsFile as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=_rejected_file(str(error), [], truncated=False),
        ) from error
    except ClientDisconnect as error:
        # Nobody is listening; nothing was locked or written yet.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Client disconnected") from error


@router.post(
    "/{community_id}/units",
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_200_OK: {
            "model": UnitsLoadReportResponse,
            "description": "Every row already existed",
        },
        **_UNITS_CSV_ERRORS,
    },
    openapi_extra=_UNITS_CSV_BODY,
)
def load_units(
    request: Request,
    response: Response,
    _: Annotated[Caller, community_guard(UNITS_MANAGE)],
    community_id: Annotated[UUID, Path()],
    session: DbSession,
    clock: AppClock,
) -> UnitsLoadReportResponse:
    """Raw `text/csv` body, read as a stream. All or nothing; see the module's CLAUDE.md.

    Existing units are skipped and reported; 201 when at least one unit was created,
    200 when every row already existed.
    """
    _require_csv(request)
    id_ = CommunityId(community_id)
    load = LoadUnits(
        PostgresCommunityRepository(session),
        PostgresUnitRepository(session),
        PostgresRulesRepository(session),
        clock,
    )
    with _units_csv_errors():
        # Early cheap answer; repeated under the lock in phase 2. The rollbacks hand the
        # connection back so that nothing is held while the body streams in (phase 1).
        load.precheck(id_)
        session.rollback()
        with stage_units(
            id_, decode_lines(_body_chunks(request)), clock, max_rows=_max_rows(request)
        ) as staged:
            report = load(id_, staged)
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


@router.patch("/{community_id}/units", responses=_UNITS_CSV_ERRORS, openapi_extra=_UNITS_CSV_BODY)
def update_coefficients(
    request: Request,
    caller: Annotated[Caller, community_guard(UNITS_MANAGE)],
    community_id: Annotated[UUID, Path()],
    session: DbSession,
    clock: AppClock,
) -> CoefficientsUpdateResponse:
    """Raw `text/csv` body in the load's format: overwrites the coefficient of every listed
    unit. All or nothing; unknown units reject the file. See the module's CLAUDE.md."""
    _require_csv(request)
    id_ = CommunityId(community_id)
    update = UpdateCoefficients(
        PostgresCommunityRepository(session),
        PostgresUnitRepository(session),
        PostgresRulesRepository(session),
        PostgresCoefficientChangeRepository(session),
        clock,
    )
    with _units_csv_errors():
        update.precheck(id_)
        session.rollback()  # hold no connection while the body streams in
        with stage_units(
            id_, decode_lines(_body_chunks(request)), clock, max_rows=_max_rows(request)
        ) as staged:
            report = update(id_, staged, caller.account_id, by_platform=caller.is_platform)
    session.commit()
    return _update_report_response(report)


def _update_report_response(report: CoefficientsUpdateReport) -> CoefficientsUpdateResponse:
    return CoefficientsUpdateResponse(
        units_updated=report.units_updated,
        unchanged=[
            UnchangedRowResponse(line=u.line, tower=u.tower, number=u.number)
            for u in report.unchanged
        ],
        total_coefficient=report.total_coefficient,
    )


@router.patch(
    "/{community_id}/units/{unit_id}",
    responses={
        **_UNIT_NOT_FOUND,
        status.HTTP_409_CONFLICT: _error(
            "Conflict with the community's state", CoefficientConflictResponse
        ),
        **_BODY_LIMITS,
        **_UNPROCESSABLE,
    },
)
def update_unit_coefficient(
    unit_id: UUID,
    body: CoefficientRequest,
    caller: Annotated[Caller, community_guard(UNITS_MANAGE)],
    community_id: Annotated[UUID, Path()],
    session: DbSession,
    clock: AppClock,
) -> UnitCoefficientResponse:
    """`{"coefficient": "1.25"}`, a string like every coefficient in the API (never a float).
    Another community's unit answers 404 exactly like a missing one."""
    update = UpdateUnitCoefficient(
        PostgresCommunityRepository(session),
        PostgresUnitRepository(session),
        PostgresRulesRepository(session),
        PostgresCoefficientChangeRepository(session),
        clock,
    )
    try:
        coefficient = parse_coefficient(body.coefficient)
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    try:
        result = update(
            CommunityId(community_id),
            UnitId(unit_id),
            coefficient,
            caller.account_id,
            by_platform=caller.is_platform,
        )
    except InvalidUnit as error:  # out of range or too many decimals, checked before the lock
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    except CommunityNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Community not found") from error
    except UnitNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Unit not found") from error
    except LoadInProgress as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    except TotalAboveLimit as error:
        raise _total_above_limit(error) from error
    session.commit()
    return UnitCoefficientResponse(
        unit=_unit_response(result.unit),
        changed=result.changed,
        total_coefficient=result.total_coefficient,
    )


@router.get("/{community_id}/units", responses=_NOT_FOUND)
def list_units(
    _: Annotated[Caller, community_guard(UNITS_MANAGE)],
    community_id: Annotated[UUID, Path()],
    session: DbSession,
) -> list[UnitResponse]:
    _require_community(session, community_id)
    units = PostgresUnitRepository(session).list(CommunityId(community_id))
    return [_unit_response(unit) for unit in units]


@router.get("/{community_id}/units/{unit_id}", responses=_UNIT_NOT_FOUND)
def get_unit(
    unit_id: UUID,
    _: Annotated[Caller, community_guard(UNITS_MANAGE)],
    community_id: Annotated[UUID, Path()],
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
        coefficient=unit.coefficient.quantize(COEFFICIENT_SCALE),
        created_at=unit.created_at,
    )


class RulesResponse(BaseModel):
    unit_with_outstanding_items_may_vote: bool
    max_proxies_per_person: int
    min_notice_days: int
    temporary_pass_days: int
    tenant_may_enter_lottery: bool
    max_people_per_tenant: int
    max_tenants_per_unit: int
    lottery_frequency: LotteryFrequency
    coefficient_tolerance: Decimal


class RulesChangeRequest(BaseModel):
    """Only the rules that change. Types are strict (`"3"` is not 3, `1` is not true) and
    `null` is rejected; the ranges are the domain's (`InvalidRules`, 422)."""

    model_config = ConfigDict(extra="forbid")

    unit_with_outstanding_items_may_vote: StrictBool | None = None
    max_proxies_per_person: StrictInt | None = None
    min_notice_days: StrictInt | None = None
    temporary_pass_days: StrictInt | None = None
    tenant_may_enter_lottery: StrictBool | None = None
    max_people_per_tenant: StrictInt | None = None
    max_tenants_per_unit: StrictInt | None = None
    lottery_frequency: LotteryFrequency | None = None
    # A string like every coefficient in the API, never a JSON number.
    coefficient_tolerance: StrictStr | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def _no_nulls(self) -> RulesChangeRequest:
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("A rule cannot be null")
        return self

    def values(self) -> dict[RuleName, RuleValue]:
        sent: dict[RuleName, RuleValue] = {}
        for name in self.model_fields_set:
            value = getattr(self, name)
            assert value is not None  # rejected by _no_nulls
            if name == RuleName.COEFFICIENT_TOLERANCE:
                value = parse_tolerance(value)  # raises InvalidRules, answered as 422
            sent[RuleName(name)] = value
        return sent


class RulesChangeResponse(BaseModel):
    rules: RulesResponse
    changed: list[RuleName]


class RuleChangeResponse(BaseModel):
    id: UUID
    rule: RuleName
    previous_value: str
    new_value: str
    changed_by: UUID
    by_platform: bool
    changed_at: datetime


def _rules_response(rules: CommunityRules) -> RulesResponse:
    return RulesResponse.model_validate({name.value: rules.value(name) for name in RuleName})


@router.get("/{community_id}/rules", responses=_NOT_FOUND)
def get_rules(
    _: Annotated[Caller, community_guard(CONFIGURE)],
    community_id: Annotated[UUID, Path()],
    session: DbSession,
) -> RulesResponse:
    """The rules in force; a rule never changed has its default."""
    _require_community(session, community_id)
    return _rules_response(PostgresRulesRepository(session).get(CommunityId(community_id)))


@router.patch(
    "/{community_id}/rules",
    responses={
        **_NOT_FOUND,
        status.HTTP_409_CONFLICT: _error(
            "Another change to these rules or to the community's units holds the lock, or "
            "the new coefficient tolerance is below the units' current total"
        ),
        **_BODY_LIMITS,
        **_UNPROCESSABLE,
    },
)
def change_rules(
    body: RulesChangeRequest,
    caller: Annotated[Caller, community_guard(CONFIGURE)],
    community_id: Annotated[UUID, Path()],
    session: DbSession,
    clock: AppClock,
) -> RulesChangeResponse:
    """Only the rules sent change, all or nothing; each one that changes is audited."""
    change = ChangeRules(
        PostgresCommunityRepository(session),
        PostgresUnitRepository(session),
        PostgresRulesRepository(session),
        PostgresRuleChangeRepository(session),
        clock,
    )
    try:
        report = change(
            CommunityId(community_id),
            body.values(),
            caller.account_id,
            by_platform=caller.is_platform,
        )
    except InvalidRules as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    except CommunityNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Community not found") from error
    except (RulesChangeInProgress, LoadInProgress, ToleranceBelowTotal) as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    session.commit()
    return RulesChangeResponse(rules=_rules_response(report.rules), changed=list(report.changed))


@router.get("/{community_id}/rules/changes", responses=_NOT_FOUND)
def list_rule_changes(
    _: Annotated[Caller, community_guard(CONFIGURE)],
    community_id: Annotated[UUID, Path()],
    session: DbSession,
) -> list[RuleChangeResponse]:
    """Every audited change, newest first."""
    _require_community(session, community_id)
    changes = PostgresRuleChangeRepository(session).list(CommunityId(community_id))
    return [
        RuleChangeResponse(
            id=c.id,
            rule=c.rule,
            previous_value=c.previous,
            new_value=c.new,
            changed_by=c.changed_by,
            by_platform=c.by_platform,
            changed_at=c.changed_at,
        )
        for c in changes
    ]
