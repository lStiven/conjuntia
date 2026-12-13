"""Endpoints on a unit's people: owners, tenants, household, and their leases (M8.2c-3).

Who may do what (approved design, `CLAUDE.md`): `units.manage` registers owners and may
close any relation or shorten a lease; only the unit's owner registers a tenant, extends,
moves or marks a lease; the owner (while the unit is not leased) or the tenant registers
household, and a household member is closed by the person who sponsored it. A person the
route creates is registered and linked to their account in the same transaction as their
relation: a refusal writes nothing.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, model_validator

from mi_conjunto.communities.api import (
    UnitBusy,
    UnitId,
    community_rules,
    unit_coefficient_changes,
    unit_coefficients,
)
from mi_conjunto.residents.adapters.access import COMMUNITY_ACCESS_RESPONSES, CommunityAccess
from mi_conjunto.residents.adapters.accounts import IdentityAccounts, IdentityInviter
from mi_conjunto.residents.adapters.postgres_repositories import (
    PostgresChangeLog,
    PostgresMembershipRepository,
    PostgresPersonRepository,
    PostgresRelationRepository,
)
from mi_conjunto.residents.application.links import Links
from mi_conjunto.residents.application.people import People
from mi_conjunto.residents.application.ports import (
    AccountAlreadyLinked,
    DuplicateDocument,
    UnitNotFound,
)
from mi_conjunto.residents.domain.actor import Actor
from mi_conjunto.residents.domain.capabilities import Capability
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.person import (
    FULL_NAME_MAX_LENGTH,
    DocumentType,
    InvalidPerson,
    PersonId,
)
from mi_conjunto.residents.domain.relations import (
    Relation,
    RelationConflict,
    RelationId,
    RelationKind,
    RelationNotFound,
    RelationRefused,
    UnitFull,
)
from mi_conjunto.shared.api import (
    AppClock,
    DbSession,
    ErrorResponse,
    Events,
    UnprocessableResponse,
)

router = APIRouter(prefix="/communities/{community_id}/units/{unit_id}", tags=["residents"])

LAST_DAY = date(9998, 12, 31)  # `end_of_local_day` needs a next day
EMAIL_MAX_LENGTH = 254
DOCUMENT_NUMBER_MAX_LENGTH = 30  # before normalisation; the domain keeps 3 to 20 characters

Member = Annotated[Actor, CommunityAccess()]
Staff = Annotated[Actor, CommunityAccess(Permission.UNITS_MANAGE)]


class PersonData(BaseModel):
    """A person to register. An adult needs a document and an email; a minor (declared by
    whoever registers them) has no account and needs neither."""

    full_name: str = Field(min_length=1, max_length=FULL_NAME_MAX_LENGTH)
    document_type: DocumentType | None = None
    document_number: str | None = Field(
        default=None, min_length=1, max_length=DOCUMENT_NUMBER_MAX_LENGTH
    )
    is_minor: bool = False
    email: str | None = Field(default=None, min_length=3, max_length=EMAIL_MAX_LENGTH)


class PersonRef(BaseModel):
    """Who the relation is for: a person already registered (`person_id`, `units.manage`
    only) or a new one (`person`). Exactly one."""

    person_id: UUID | None = None
    person: PersonData | None = None

    @model_validator(mode="after")
    def exactly_one(self) -> Self:
        if (self.person_id is None) == (self.person is None):
            raise ValueError("Give either person_id or person")
        return self


class RegisterTenantRequest(PersonRef):
    start: date = Field(le=LAST_DAY)
    end: date = Field(le=LAST_DAY)


class RegisterHouseholdRequest(PersonRef):
    # The owner or tenant who answers for the member. Whoever is one registers under
    # themselves and may omit it; `units.manage` must name one.
    sponsor_person_id: UUID | None = None


class ChangeLeaseEndRequest(BaseModel):
    end: date = Field(le=LAST_DAY)


class ChangeLeaseDatesRequest(BaseModel):
    start: date = Field(le=LAST_DAY)
    end: date | None = Field(default=None, le=LAST_DAY)


class RelationResponse(BaseModel):
    id: UUID
    person_id: UUID
    unit_id: UUID
    kind: RelationKind
    slot: int
    sponsor_person_id: UUID | None
    valid_from: datetime
    valid_until: datetime | None
    not_renewing: bool


class UnitPersonResponse(RelationResponse):
    full_name: str
    is_minor: bool
    # Whether the person has an account: the only two states the screen tells apart (author,
    # 2026-12-12). An adult still waiting for the invitation to be accepted has none yet.
    has_account: bool


class CoefficientChangeResponse(BaseModel):
    id: UUID
    # Coefficients are strings with six decimals, like every coefficient of the API.
    previous_coefficient: str
    new_coefficient: str
    changed_by: UUID
    # The person the account has in this community; `None` when the platform changed it.
    changed_by_name: str | None
    by_platform: bool
    changed_at: datetime


class RegisteredResponse(BaseModel):
    person_id: UUID
    relation: RelationResponse


_UNIT_ERRORS: dict[int | str, dict[str, object]] = {
    **COMMUNITY_ACCESS_RESPONSES,
    status.HTTP_404_NOT_FOUND: {
        "model": ErrorResponse,
        "description": "Unit or relation not found",
    },
    status.HTTP_409_CONFLICT: {
        "model": ErrorResponse,
        "description": "A cap is reached, the person already holds an excluding relation, the "
        "document is registered or the unit is busy",
    },
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": UnprocessableResponse,
        "description": "A rule refuses the data or the dates",
    },
}

_STATUS: dict[type[Exception], int] = {
    UnitNotFound: status.HTTP_404_NOT_FOUND,
    RelationNotFound: status.HTTP_404_NOT_FOUND,
    RelationRefused: status.HTTP_422_UNPROCESSABLE_CONTENT,
    InvalidPerson: status.HTTP_422_UNPROCESSABLE_CONTENT,
    UnitFull: status.HTTP_409_CONFLICT,
    RelationConflict: status.HTTP_409_CONFLICT,
    DuplicateDocument: status.HTTP_409_CONFLICT,
    AccountAlreadyLinked: status.HTTP_409_CONFLICT,
    UnitBusy: status.HTTP_409_CONFLICT,
}


@contextmanager
def refusals() -> Iterator[None]:
    """A domain refusal is answered with its status and its message (never a document)."""
    try:
        yield
    except tuple(_STATUS) as error:
        code = next(_STATUS[kind] for kind in type(error).__mro__ if kind in _STATUS)
        raise HTTPException(code, detail=str(error)) from error


def forbidden(message: str) -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, detail=message)


def _people(session: DbSession, clock: AppClock, events: Events) -> People:
    persons = PostgresPersonRepository(session)
    return People(
        persons,
        PostgresRelationRepository(session),
        PostgresChangeLog(session),
        lambda community_id: community_rules(session, community_id),
        events,
        clock,
        IdentityAccounts(session),
        Links(persons, PostgresMembershipRepository(session)),
        inviter=IdentityInviter(session, clock),
    )


def _relation_response(relation: Relation) -> RelationResponse:
    return RelationResponse(
        id=relation.id,
        person_id=relation.person_id,
        unit_id=relation.unit_id,
        kind=relation.kind,
        slot=relation.slot,
        sponsor_person_id=relation.sponsor_person_id,
        valid_from=relation.valid_from,
        valid_until=relation.valid_until,
        not_renewing=relation.ending_confirmed_at is not None,
    )


def _person_of(people: People, actor: Actor, ref: PersonRef) -> PersonId:
    """The person the relation is for, registering them if the request carries their data."""
    if ref.person_id is not None:
        if not actor.has(Permission.UNITS_MANAGE):
            raise forbidden("Only units.manage names a person already registered")
        return PersonId(ref.person_id)
    assert ref.person is not None  # the model allows exactly one
    data = ref.person
    return people.register_person(
        actor.community_id,
        actor.account_id,
        full_name=data.full_name,
        document_type=data.document_type,
        document_number=data.document_number,
        is_minor=data.is_minor,
        email=data.email,
        # Only who may know whether an address has an account links at once; for anyone else
        # the answer would reveal it (and attach a stranger's account here).
        link_account=actor.has(Permission.UNITS_MANAGE),
    ).id


def _acting_owner(actor: Actor, unit_id: UnitId) -> PersonId | None:
    """`None` is the administrator (units.manage); otherwise the unit's owner. Anyone else is
    refused with 403."""
    if actor.has(Permission.UNITS_MANAGE):
        return None
    if actor.owns(unit_id) and actor.person_id is not None:
        return actor.person_id
    raise forbidden("Only an owner of this unit, or units.manage, may do this")


def _owner_only(actor: Actor, unit_id: UnitId) -> PersonId:
    if actor.owns(unit_id) and actor.person_id is not None:
        return actor.person_id
    raise forbidden("Only an owner of this unit may do this")


@router.get(
    "/relations",
    responses={
        **COMMUNITY_ACCESS_RESPONSES,
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Community or unit not found, or the account is not a member of it",
        },
    },
)
def list_unit_people(
    unit_id: UUID, actor: Member, session: DbSession, clock: AppClock
) -> list[UnitPersonResponse]:
    """Who is, or will be, related to the unit. Needs `units.manage` or a relation with it.
    Names only, never a document or an address."""
    unit = UnitId(unit_id)
    if not (actor.has(Permission.UNITS_MANAGE) or actor.related_to(unit)):
        raise forbidden("Not related to this unit")
    if unit not in unit_coefficients(session, actor.community_id, [unit]):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Unit not found")
    relations = [
        r
        for r in PostgresRelationRepository(session).not_ended(
            actor.community_id, unit, clock.now()
        )
        if not r.cancelled
    ]
    people = PostgresPersonRepository(session).summaries(
        actor.community_id, {r.person_id for r in relations}
    )
    return [
        UnitPersonResponse(
            **_relation_response(r).model_dump(),
            full_name=people[r.person_id].full_name,
            is_minor=people[r.person_id].is_minor,
            has_account=people[r.person_id].has_account,
        )
        for r in relations
    ]


@router.get(
    "/coefficient-changes",
    responses={
        **COMMUNITY_ACCESS_RESPONSES,
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Community or unit not found",
        },
    },
)
def list_coefficient_changes(
    unit_id: UUID, actor: Staff, session: DbSession
) -> list[CoefficientChangeResponse]:
    """The audited changes of the unit's coefficient, newest first. Needs `units.manage`."""
    unit = UnitId(unit_id)
    if unit not in unit_coefficients(session, actor.community_id, [unit]):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Unit not found")
    changes = unit_coefficient_changes(session, actor.community_id, unit)
    names = PostgresPersonRepository(session).names_by_account(
        actor.community_id, {c.changed_by for c in changes}
    )
    return [
        CoefficientChangeResponse(
            id=c.id,
            previous_coefficient=f"{c.previous:.6f}",
            new_coefficient=f"{c.new:.6f}",
            changed_by=c.changed_by,
            changed_by_name=None if c.by_platform else names.get(c.changed_by),
            by_platform=c.by_platform,
            changed_at=c.changed_at,
        )
        for c in changes
    ]


@router.post("/owners", status_code=status.HTTP_201_CREATED, responses=_UNIT_ERRORS)
def register_owner(
    unit_id: UUID,
    body: PersonRef,
    actor: Staff,
    session: DbSession,
    clock: AppClock,
    events: Events,
) -> RegisteredResponse:
    """Rule 1: only `units.manage` registers owners, at most 2 per unit."""
    people = _people(session, clock, events)
    with refusals():
        person = _person_of(people, actor, body)
        relation = people.register_owner(
            actor.community_id, UnitId(unit_id), person, actor.account_id
        )
    session.commit()
    return RegisteredResponse(person_id=person, relation=_relation_response(relation))


@router.post("/tenants", status_code=status.HTTP_201_CREATED, responses=_UNIT_ERRORS)
def register_tenant(
    unit_id: UUID,
    body: RegisterTenantRequest,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    events: Events,
) -> RegisteredResponse:
    """Only an owner of the unit registers a tenant (the administrator does not). The lease
    starts today or up to 90 days ahead and ends at the end of `end` (Bogotá)."""
    owner = _owner_only(actor, UnitId(unit_id))
    people = _people(session, clock, events)
    with refusals():
        person = _person_of(people, actor, body)
        relation = people.register_tenant(
            actor.community_id,
            UnitId(unit_id),
            person,
            owner_id=owner,
            start=body.start,
            end=body.end,
            by=actor.account_id,
        )
    session.commit()
    return RegisteredResponse(person_id=person, relation=_relation_response(relation))


@router.post("/household", status_code=status.HTTP_201_CREATED, responses=_UNIT_ERRORS)
def register_household(
    unit_id: UUID,
    body: RegisterHouseholdRequest,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    events: Events,
) -> RegisteredResponse:
    """Rule 2. The owner (while the unit is not leased) or the tenant registers under
    themselves; `units.manage` names the sponsor. At most 4 per unit, owners not counted."""
    unit = UnitId(unit_id)
    staff = actor.has(Permission.UNITS_MANAGE)
    if staff:
        if body.sponsor_person_id is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Name the sponsor_person_id"
            )
        sponsor = PersonId(body.sponsor_person_id)
    else:
        if not actor.can(Capability.ADMINISTER_HOUSEHOLD, unit) or actor.person_id is None:
            raise forbidden("Only an owner or a tenant of this unit registers its household")
        if body.sponsor_person_id not in (None, actor.person_id):
            raise forbidden("Nobody registers household under someone else")
        sponsor = actor.person_id
    people = _people(session, clock, events)
    with refusals():
        person = _person_of(people, actor, body)
        relation = people.register_household(
            actor.community_id, unit, person, sponsor_id=sponsor, by=actor.account_id
        )
    session.commit()
    return RegisteredResponse(person_id=person, relation=_relation_response(relation))


@router.post("/relations/{relation_id}/close", responses=_UNIT_ERRORS)
def close_relation(
    unit_id: UUID,
    relation_id: UUID,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    events: Events,
) -> list[RelationResponse]:
    """Ends it now (cancels it if it has not started), with the household it sponsored.
    `units.manage` closes any; whoever sponsored a household member closes that member."""
    unit = UnitId(unit_id)
    if not actor.has(Permission.UNITS_MANAGE):
        found = next(
            (
                r
                for r in PostgresRelationRepository(session).not_ended(
                    actor.community_id, unit, clock.now()
                )
                if r.id == relation_id
            ),
            None,
        )
        if found is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Relation not found")
        if found.kind is not RelationKind.HOUSEHOLD or found.sponsor_person_id != actor.person_id:
            raise forbidden("Only units.manage, or the sponsor of a household member, closes it")
    with refusals():
        changes = _people(session, clock, events).close(
            actor.community_id, unit, RelationId(relation_id), actor.account_id
        )
    session.commit()
    return [_relation_response(change.relation) for change in changes]


@router.post("/relations/{relation_id}/lease-end", responses=_UNIT_ERRORS)
def change_lease_end(
    unit_id: UUID,
    relation_id: UUID,
    body: ChangeLeaseEndRequest,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    events: Events,
) -> list[RelationResponse]:
    """An owner extends a lease before it expires (never one marked "not renewing", never over
    a later tenant); `units.manage` may also shorten it. The household follows."""
    owner = _acting_owner(actor, UnitId(unit_id))
    with refusals():
        changes = _people(session, clock, events).change_lease_end(
            actor.community_id,
            UnitId(unit_id),
            RelationId(relation_id),
            end=body.end,
            owner_id=owner,
            by=actor.account_id,
        )
    session.commit()
    return [_relation_response(change.relation) for change in changes]


@router.post("/relations/{relation_id}/not-renewing", responses=_UNIT_ERRORS)
def confirm_not_renewing(
    unit_id: UUID,
    relation_id: UUID,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    events: Events,
) -> RelationResponse:
    """Only an owner confirms a lease will not be renewed: a successor may then be registered."""
    owner = _owner_only(actor, UnitId(unit_id))
    with refusals():
        change = _people(session, clock, events).confirm_not_renewing(
            actor.community_id,
            UnitId(unit_id),
            RelationId(relation_id),
            owner_id=owner,
            by=actor.account_id,
        )
    session.commit()
    return _relation_response(change.relation)


@router.post("/relations/{relation_id}/lease-dates", responses=_UNIT_ERRORS)
def change_lease_dates(
    unit_id: UUID,
    relation_id: UUID,
    body: ChangeLeaseDatesRequest,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    events: Events,
) -> list[RelationResponse]:
    """An owner moves a tenancy that has not started (a lease renewal arranged ahead)."""
    owner = _owner_only(actor, UnitId(unit_id))
    with refusals():
        changes = _people(session, clock, events).change_dates(
            actor.community_id,
            UnitId(unit_id),
            RelationId(relation_id),
            owner_id=owner,
            start=body.start,
            end=body.end,
            by=actor.account_id,
        )
    session.commit()
    return [_relation_response(change.relation) for change in changes]
