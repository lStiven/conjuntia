"""FastAPI endpoints of residents: roles and their assignments, and the first administrator.

Every route here is under `/communities/{community_id}`. Roles need `community.configure`; the
first administrator is the platform's. A domain error is answered with its status and its
message (domain messages never carry a document or an address).
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from mi_conjunto.communities.api import CommunityId, community_exists, community_rules
from mi_conjunto.identity.api import PLATFORM_ADMINISTRATOR_RESPONSES, PlatformAdministratorId
from mi_conjunto.residents.adapters.access import COMMUNITY_ACCESS_RESPONSES, CommunityAccess
from mi_conjunto.residents.adapters.accounts import IdentityAccounts, IdentityInviter
from mi_conjunto.residents.adapters.postgres_repositories import (
    PostgresAssignmentRepository,
    PostgresChangeLog,
    PostgresMembershipRepository,
    PostgresPersonRepository,
    PostgresRelationRepository,
    PostgresRoleRepository,
)
from mi_conjunto.residents.application.invitations import CompleteLink, Completion
from mi_conjunto.residents.application.links import Links
from mi_conjunto.residents.application.onboarding import Onboarding
from mi_conjunto.residents.application.people import People
from mi_conjunto.residents.application.ports import (
    AccountAlreadyLinked,
    AssignmentConflict,
    AssignmentNotFound,
    DuplicateDocument,
    DuplicateRole,
    LastAdministrator,
    NoAccountForAddress,
    NothingToComplete,
    PersonNotFound,
    RoleBusy,
    RoleNotFound,
    StaffBusy,
)
from mi_conjunto.residents.application.roles import Roles
from mi_conjunto.residents.application.staff import RegisterStaff
from mi_conjunto.residents.domain.actor import Actor
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.person import (
    FULL_NAME_MAX_LENGTH,
    DocumentType,
    InvalidPerson,
    PersonId,
)
from mi_conjunto.residents.domain.roles import (
    ROLE_NAME_MAX_LENGTH,
    AssignmentId,
    Role,
    RoleAssignment,
    RoleForbidden,
    RoleId,
    RoleRefused,
)
from mi_conjunto.residents.domain.staff import StaffLimitReached
from mi_conjunto.shared.api import (
    AppClock,
    CommunityContext,
    DbSession,
    ErrorResponse,
    Events,
    UnprocessableResponse,
    end_of_local_day,
)

router = APIRouter(prefix="/communities/{community_id}", tags=["residents"])

# Latest calendar day a request may name: `end_of_local_day` needs a next day to exist.
LAST_DAY = date(9998, 12, 31)
EMAIL_MAX_LENGTH = 254
DOCUMENT_NUMBER_MAX_LENGTH = 30  # before normalisation; the domain keeps 3 to 20 characters

Configure = Annotated[Actor, CommunityAccess(Permission.COMMUNITY_CONFIGURE)]


class RoleResponse(BaseModel):
    id: UUID
    name: str
    permissions: list[Permission]
    system: bool


class CreateRoleRequest(BaseModel):
    name: str = Field(min_length=1, max_length=ROLE_NAME_MAX_LENGTH)
    permissions: list[Permission] = Field(min_length=1, max_length=len(Permission))


class AssignRoleRequest(BaseModel):
    person_id: UUID
    role_id: UUID
    # A calendar day typed by a person: the assignment ends at the end of that day in
    # `America/Bogota`. Absent: permanent (the only choice for `administrator`).
    until: date | None = Field(default=None, le=LAST_DAY)


class AssignmentResponse(BaseModel):
    id: UUID
    person_id: UUID
    role_id: UUID
    granted_by: UUID
    valid_from: datetime
    valid_until: datetime | None


class FirstAdministratorRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=FULL_NAME_MAX_LENGTH)
    document_type: DocumentType
    document_number: str = Field(min_length=1, max_length=DOCUMENT_NUMBER_MAX_LENGTH)
    email: str = Field(min_length=3, max_length=EMAIL_MAX_LENGTH)


class FirstAdministratorResponse(BaseModel):
    person_id: UUID
    assignment_id: UUID


def _error(description: str) -> dict[str, object]:
    return {"model": ErrorResponse, "description": description}


def _unprocessable(description: str) -> dict[str, object]:
    return {"model": UnprocessableResponse, "description": description}


def _refused(error: Exception, code: int) -> HTTPException:
    return HTTPException(code, detail=str(error))


def _roles(session: DbSession, clock: AppClock) -> Roles:
    return Roles(
        PostgresPersonRepository(session),
        PostgresRoleRepository(session),
        PostgresAssignmentRepository(session),
        clock,
    )


def _role_response(role: Role) -> RoleResponse:
    return RoleResponse(
        id=role.id,
        name=role.name,
        permissions=sorted(role.permissions),
        system=role.system,
    )


def _assignment_response(assignment: RoleAssignment) -> AssignmentResponse:
    return AssignmentResponse(
        id=assignment.id,
        person_id=assignment.person_id,
        role_id=assignment.role_id,
        granted_by=assignment.granted_by,
        valid_from=assignment.valid_from,
        valid_until=assignment.valid_until,
    )


@router.get("/roles", responses=COMMUNITY_ACCESS_RESPONSES)
def list_roles(actor: Configure, session: DbSession) -> list[RoleResponse]:
    """The community's roles, system roles included. Not paginated: a community has a handful."""
    roles = PostgresRoleRepository(session).all(actor.community_id)
    return [_role_response(role) for role in roles]


@router.post(
    "/roles",
    status_code=status.HTTP_201_CREATED,
    responses={
        **COMMUNITY_ACCESS_RESPONSES,
        status.HTTP_409_CONFLICT: _error("A role with that name already exists"),
        status.HTTP_422_UNPROCESSABLE_CONTENT: _unprocessable("Invalid name or permissions"),
    },
)
def create_role(
    body: CreateRoleRequest, actor: Configure, session: DbSession, clock: AppClock
) -> RoleResponse:
    """Creates a role from the catalogue. Nobody creates one with a permission they do not
    hold (403). A role is never edited afterwards."""
    try:
        role = _roles(session, clock).create_role(
            actor.community_id, actor.grantor(), body.name, body.permissions
        )
    except RoleRefused as error:
        raise _refused(error, status.HTTP_422_UNPROCESSABLE_CONTENT) from error
    except RoleForbidden as error:
        raise _refused(error, status.HTTP_403_FORBIDDEN) from error
    except DuplicateRole as error:
        raise _refused(error, status.HTTP_409_CONFLICT) from error
    session.commit()
    return _role_response(role)


@router.get("/role-assignments", responses=COMMUNITY_ACCESS_RESPONSES)
def list_role_assignments(
    actor: Configure, session: DbSession, clock: AppClock
) -> list[AssignmentResponse]:
    """The assignments in force now."""
    found = PostgresAssignmentRepository(session).in_force(actor.community_id, clock.now())
    return [_assignment_response(assignment) for assignment in found]


_ASSIGNMENT_ERRORS: dict[int | str, dict[str, object]] = {
    **COMMUNITY_ACCESS_RESPONSES,
    status.HTTP_404_NOT_FOUND: _error("Community, person, role or assignment not found"),
    status.HTTP_409_CONFLICT: _error("The person already holds that role then, or a guard refused"),
    status.HTTP_422_UNPROCESSABLE_CONTENT: _unprocessable("Invalid date or assignment"),
}


@router.post(
    "/role-assignments",
    status_code=status.HTTP_201_CREATED,
    responses=_ASSIGNMENT_ERRORS,
)
def assign_role(
    body: AssignRoleRequest, actor: Configure, session: DbSession, clock: AppClock
) -> AssignmentResponse:
    """Gives a person with an account a role, permanently or until the end of a day. Nobody
    assigns a role with a permission they lack, only an administrator assigns `administrator`,
    and nobody assigns a role to themselves (403)."""
    until = None if body.until is None else end_of_local_day(body.until)
    try:
        assignment = _roles(session, clock).assign(
            actor.community_id,
            actor.grantor(),
            PersonId(body.person_id),
            RoleId(body.role_id),
            until,
        )
    except RoleNotFound as error:
        raise _refused(error, status.HTTP_404_NOT_FOUND) from error
    except RoleForbidden as error:
        raise _refused(error, status.HTTP_403_FORBIDDEN) from error
    except RoleRefused as error:
        raise _refused(error, status.HTTP_422_UNPROCESSABLE_CONTENT) from error
    except AssignmentConflict as error:
        raise _refused(error, status.HTTP_409_CONFLICT) from error
    session.commit()
    return _assignment_response(assignment)


@router.post("/role-assignments/{assignment_id}/end", responses=_ASSIGNMENT_ERRORS)
def end_role_assignment(
    assignment_id: UUID, actor: Configure, session: DbSession, clock: AppClock
) -> AssignmentResponse:
    """Ends an assignment now. A community keeps at least one active administrator (409). Ending
    needs what granting needs (403): every permission of the role, and being an administrator to
    end `administrator`."""
    try:
        ended = _roles(session, clock).end(
            actor.community_id, actor.grantor(), AssignmentId(assignment_id)
        )
    except AssignmentNotFound as error:
        raise _refused(error, status.HTTP_404_NOT_FOUND) from error
    except RoleForbidden as error:
        raise _refused(error, status.HTTP_403_FORBIDDEN) from error
    except (LastAdministrator, RoleBusy, RoleRefused) as error:
        raise _refused(error, status.HTTP_409_CONFLICT) from error
    session.commit()
    return _assignment_response(ended)


@router.post(
    "/administrators",
    status_code=status.HTTP_201_CREATED,
    responses={
        **PLATFORM_ADMINISTRATOR_RESPONSES,
        status.HTTP_404_NOT_FOUND: _error("Community not found"),
        status.HTTP_409_CONFLICT: _error(
            "The document is registered, the address has no account yet, or its account "
            "already has a person here"
        ),
        status.HTTP_422_UNPROCESSABLE_CONTENT: _unprocessable("Invalid person"),
    },
)
def create_first_administrator(
    body: FirstAdministratorRequest,
    platform: PlatformAdministratorId,
    community_id: CommunityContext,
    session: DbSession,
    clock: AppClock,
    events: Events,
) -> FirstAdministratorResponse:
    """The platform names a community's administrator. The address must already have an account
    (invite it with `POST /identity/invitations` first): the person is linked at once and holds
    `administrator`, permanently."""
    community = CommunityId(community_id)
    if not community_exists(session, community):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Community not found")
    persons = PostgresPersonRepository(session)
    people = People(
        persons,
        PostgresRelationRepository(session),
        PostgresChangeLog(session),
        lambda community_id: community_rules(session, community_id),
        events,
        clock,
        IdentityAccounts(session),
        Links(persons, PostgresMembershipRepository(session)),
    )
    grantor = Actor.platform(platform, community).grantor()
    try:
        person, assignment = Onboarding(people, _roles(session, clock)).first_administrator(
            community,
            grantor,
            platform,
            full_name=body.full_name,
            document_type=body.document_type,
            document_number=body.document_number,
            email=body.email,
        )
    except InvalidPerson as error:
        raise _refused(error, status.HTTP_422_UNPROCESSABLE_CONTENT) from error
    except (DuplicateDocument, NoAccountForAddress, AccountAlreadyLinked) as error:
        raise _refused(error, status.HTTP_409_CONFLICT) from error
    session.commit()
    return FirstAdministratorResponse(person_id=person.id, assignment_id=assignment.id)


class StaffRequest(BaseModel):
    """Someone who works for the community without living in it (a guard, a cleaner). An
    adult who will hold a role, so a document and an email are required."""

    full_name: str = Field(min_length=1, max_length=FULL_NAME_MAX_LENGTH)
    document_type: DocumentType
    document_number: str = Field(min_length=1, max_length=DOCUMENT_NUMBER_MAX_LENGTH)
    email: str = Field(min_length=3, max_length=EMAIL_MAX_LENGTH)


class StaffResponse(BaseModel):
    person_id: UUID


@router.post(
    "/staff",
    status_code=status.HTTP_201_CREATED,
    responses={
        **COMMUNITY_ACCESS_RESPONSES,
        status.HTTP_409_CONFLICT: _error(
            "The document is registered, the address's account already has a person here, or "
            "another staff registration is in progress"
        ),
        status.HTTP_422_UNPROCESSABLE_CONTENT: _unprocessable("Invalid person"),
        status.HTTP_429_TOO_MANY_REQUESTS: _error(
            "The community registered 20 staff in the last hour; `Retry-After` says when a "
            "place frees"
        ),
    },
)
def register_staff(
    body: StaffRequest,
    actor: Annotated[Actor, CommunityAccess(Permission.UNITS_MANAGE)],
    session: DbSession,
    clock: AppClock,
    events: Events,
) -> StaffResponse:
    """Registers a person with no unit (author, 2026-12-09): linked at once if the address has
    an account, otherwise invited by email. They get access by being assigned a role
    (`POST /role-assignments`, e.g. `guard`); until then they are not a member."""
    persons = PostgresPersonRepository(session)
    people = People(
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
    try:
        person = RegisterStaff(people, PostgresChangeLog(session), clock)(
            actor.community_id,
            actor.account_id,
            full_name=body.full_name,
            document_type=body.document_type,
            document_number=body.document_number,
            email=body.email,
        )
    except StaffLimitReached as error:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(error),
            headers={"Retry-After": str(max(1, math.ceil(error.wait.total_seconds())))},
        ) from error
    except InvalidPerson as error:
        raise _refused(error, status.HTTP_422_UNPROCESSABLE_CONTENT) from error
    except (DuplicateDocument, AccountAlreadyLinked, StaffBusy) as error:
        raise _refused(error, status.HTTP_409_CONFLICT) from error
    session.commit()
    return StaffResponse(person_id=person.id)


class CompletionResponse(BaseModel):
    outcome: Completion


@router.post(
    "/people/{person_id}/invitation",
    responses={
        **COMMUNITY_ACCESS_RESPONSES,
        status.HTTP_404_NOT_FOUND: _error("Community or person not found"),
        status.HTTP_409_CONFLICT: _error(
            "The person has an account or no address waiting, that account already has a "
            "person here, or the address cannot be invited now: another inviter holds an open "
            "invitation, or this community invited it less than five minutes ago"
        ),
    },
)
def complete_link(
    person_id: UUID,
    actor: Annotated[Actor, CommunityAccess(Permission.UNITS_MANAGE)],
    session: DbSession,
    clock: AppClock,
) -> CompletionResponse:
    """Finishes the link of a person waiting at an address: linked at once if the address now
    has an account, otherwise invited by email (72 hours). A new invitation replaces the open
    one only when the invitation rules allow it (409 otherwise)."""
    persons = PostgresPersonRepository(session)
    use_case = CompleteLink(
        persons,
        IdentityAccounts(session),
        Links(persons, PostgresMembershipRepository(session)),
        IdentityInviter(session, clock),
    )
    try:
        outcome = use_case(actor.community_id, PersonId(person_id))
    except PersonNotFound as error:
        raise _refused(error, status.HTTP_404_NOT_FOUND) from error
    except NothingToComplete as error:
        # An invitation the rules refuse (another inviter's is open) still leaves the staff's
        # vouch for the address: keep it, so the activation of that address links the person.
        # Nothing else was written before this error, so committing changes nothing more.
        session.commit()
        raise _refused(error, status.HTTP_409_CONFLICT) from error
    except AccountAlreadyLinked as error:
        raise _refused(error, status.HTTP_409_CONFLICT) from error
    session.commit()
    return CompletionResponse(outcome=outcome)
