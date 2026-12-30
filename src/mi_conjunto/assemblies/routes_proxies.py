"""FastAPI endpoints of proxies (M11.3), under an assembly.

An owner names a resident to stand for their unit until the assembly opens and can take it
back until then: with the code the resident gave them, or by id when they are of the same unit.
The convener reads every proxy of the assembly; an owner, those of their units; a holder, those
they hold.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Final, Self
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, model_validator

from mi_conjunto.assemblies.adapters.postgres_repositories import (
    CommunityRulesInForce,
    PostgresAssemblyRepository,
    PostgresProxyCodeRepository,
    PostgresProxyRepository,
    PostgresUnitFacts,
    ResidentsOwners,
    ResidentsPeople,
)
from mi_conjunto.assemblies.application.proxies import (
    NamedProxy,
    NotAnOwner,
    NotYourProxy,
    Proxies,
)
from mi_conjunto.assemblies.application.reading import MayNotRead
from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.assemblies.domain.proxy import HolderCode, ProxyId
from mi_conjunto.assemblies.routes_errors import (
    ANSWERED,
    OWN_FORBIDDEN,
    AssemblyRefusal,
    acting_person,
    conflict,
    http_error,
)
from mi_conjunto.assemblies.routes_reading import reader_of, reading
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.residents.api import (
    COMMUNITY_ACCESS_RESPONSES,
    Actor,
    CommunityAccess,
)
from mi_conjunto.shared.api import AppClock, DbSession, ErrorResponse, UnprocessableResponse

router = APIRouter(
    prefix="/communities/{community_id}/assemblies/{assembly_id}/proxies",
    tags=["assemblies"],
)

Member = Annotated[Actor, CommunityAccess()]

_ERRORS: Final[dict[int | str, dict[str, object]]] = {
    **COMMUNITY_ACCESS_RESPONSES,
    status.HTTP_404_NOT_FOUND: {
        "model": AssemblyRefusal | ErrorResponse,
        "description": (
            "No such assembly or proxy, as a text; or `holder_not_found`: the code or the id "
            "names nobody this owner may name"
        ),
    },
    **OWN_FORBIDDEN,
    **conflict(
        "The assembly already opened, the unit already has a proxy, the holder is at the "
        "community's limit, the holder or the unit is in use by another change, or the proxy is "
        "no longer granted"
    ),
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": UnprocessableResponse,
        "description": "An owner cannot name themselves, and names a holder in exactly one way",
    },
}


class GrantRequest(BaseModel):
    """The holder, in exactly one of the two ways."""

    unit_id: UUID
    grantee_person_id: UUID | None = None  # only someone related to that same unit
    holder_code: str | None = None  # the code they gave the owner; case and spaces do not matter

    @model_validator(mode="after")
    def _one_way(self) -> Self:
        if (self.grantee_person_id is None) == (self.holder_code is None):
            raise ValueError("Send exactly one of grantee_person_id and holder_code")
        return self

    @property
    def holder(self) -> UUID | HolderCode:
        return self.grantee_person_id or HolderCode(self.holder_code or "")


class HolderRequest(BaseModel):
    code: str


class HolderResponse(BaseModel):
    name: str


class ProxyResponse(BaseModel):
    id: UUID
    unit_id: UUID
    tower: str
    number: str
    grantor_person_id: UUID
    grantor_name: str
    grantee_person_id: UUID
    grantee_name: str
    status: str  # `granted`, `revoked` (by an owner) or `void` (the grantor stopped being owner)
    granted_at: datetime
    ended_at: datetime | None


def _response(named: NamedProxy) -> ProxyResponse:
    proxy = named.proxy
    return ProxyResponse(
        id=proxy.id,
        unit_id=proxy.unit_id,
        tower=named.tower,
        number=named.number,
        grantor_person_id=proxy.grantor_person,
        grantor_name=named.grantor_name,
        grantee_person_id=proxy.grantee_person,
        grantee_name=named.grantee_name,
        status=proxy.status.value,
        granted_at=proxy.granted_at,
        ended_at=proxy.ended_at,
    )


def _proxies(session: DbSession, clock: AppClock) -> Proxies:
    return Proxies(
        PostgresAssemblyRepository(session),
        PostgresProxyRepository(session),
        PostgresProxyCodeRepository(session),
        ResidentsOwners(session),
        ResidentsPeople(session),
        PostgresUnitFacts(session),
        CommunityRulesInForce(session),
        clock,
    )


@router.post("", status_code=status.HTTP_201_CREATED, responses=_ERRORS)
def grant_proxy(
    assembly_id: UUID, body: GrantRequest, actor: Member, session: DbSession, clock: AppClock
) -> ProxyResponse:
    """An owner names a resident to stand for their unit at this assembly, until it opens.
    403 when the caller is not an owner of the unit."""
    try:
        granted = _proxies(session, clock).grant(
            CommunityId(actor.community_id),
            AssemblyId(assembly_id),
            unit_id=UnitId(body.unit_id),
            grantor_person=acting_person(actor, NotAnOwner()),
            holder=body.holder,
            by_account=actor.account_id,
        )
    except ANSWERED as error:
        raise http_error(error) from error
    session.commit()
    return _response(granted)


@router.post("/holder", responses=_ERRORS)
def find_holder(
    assembly_id: UUID, body: HolderRequest, actor: Member, session: DbSession, clock: AppClock
) -> HolderResponse:
    """The name of the resident whose code this is, so an owner confirms who it is before
    granting. A `POST` with the code in the body, so it stays out of the access logs. It
    does not spend the code: granting the proxy does."""
    try:
        name = _proxies(session, clock).holder_name(
            CommunityId(actor.community_id),
            AssemblyId(assembly_id),
            HolderCode(body.code),
            person=acting_person(actor, NotAnOwner()),
            owns_a_unit=bool(reader_of(actor).owned),
        )
    except ANSWERED as error:
        raise http_error(error) from error
    return HolderResponse(name=name)


@router.post("/{proxy_id}/revoke", responses=_ERRORS)
def revoke_proxy(
    assembly_id: UUID, proxy_id: UUID, actor: Member, session: DbSession, clock: AppClock
) -> ProxyResponse:
    """Takes the proxy back (who granted it, or an owner of the unit), until the assembly
    opens. 403 for anyone else."""
    try:
        revoked = _proxies(session, clock).revoke(
            CommunityId(actor.community_id),
            AssemblyId(assembly_id),
            ProxyId(proxy_id),
            by_person=acting_person(actor, NotYourProxy()),
            by_account=actor.account_id,
        )
    except ANSWERED as error:
        raise http_error(error) from error
    session.commit()
    return _response(revoked)


@router.get("", responses=_ERRORS)
def list_proxies(
    assembly_id: UUID, actor: Member, session: DbSession, clock: AppClock
) -> list[ProxyResponse]:
    """Every proxy of the assembly for whoever convenes; for anyone else who may read it, those
    they hold granted and those of the units they own, from the moment they own them."""
    community = CommunityId(actor.community_id)
    reader = reader_of(actor)
    try:
        assembly = reading(session, clock).assembly(community, AssemblyId(assembly_id), reader)
        proxies = _proxies(session, clock)
        if reader.convenes:
            found = proxies.every(community, assembly.id)
        else:
            person = acting_person(actor, MayNotRead())
            found = proxies.of(community, assembly, person, reader.owned)
    except ANSWERED as error:
        raise http_error(error) from error
    return [_response(named) for named in found]
