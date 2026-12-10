"""FastAPI endpoints of proxies (M11.3), under an assembly.

An owner names a resident to stand for their unit until the assembly opens and can take it
back until then. The convener reads every proxy of the assembly; anyone else reads those they
granted or hold.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Final
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from mi_conjunto.assemblies.adapters.postgres_repositories import (
    CommunityRulesInForce,
    PostgresAssemblyRepository,
    PostgresProxyRepository,
    ResidentsOwners,
    ResidentsPeople,
)
from mi_conjunto.assemblies.application.ports import AssemblyNotFound
from mi_conjunto.assemblies.application.proxies import (
    GranteeNotFound,
    NotAnOwner,
    NotYourProxy,
    Proxies,
    ProxyNotFound,
)
from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.assemblies.domain.proxy import Proxy, ProxyId, ProxyRefused, SelfProxy
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.residents.api import (
    COMMUNITY_ACCESS_RESPONSES,
    Actor,
    CommunityAccess,
    Permission,
    PersonBusy,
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
        "model": ErrorResponse,
        "description": "No such assembly, proxy or proxy holder",
    },
    status.HTTP_409_CONFLICT: {
        "model": ErrorResponse,
        "description": (
            "The assembly already opened, the unit already has a proxy, the holder is at the "
            "community's limit, or the proxy is no longer granted"
        ),
    },
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": UnprocessableResponse,
        "description": "An owner cannot name themselves",
    },
}


class GrantRequest(BaseModel):
    unit_id: UUID
    grantee_person_id: UUID  # a resident of the community with an account


class ProxyResponse(BaseModel):
    id: UUID
    unit_id: UUID
    grantor_person_id: UUID
    grantee_person_id: UUID
    status: str  # `granted`, `revoked` (by an owner) or `void` (the grantor stopped being owner)
    granted_at: datetime
    ended_at: datetime | None


def _response(proxy: Proxy) -> ProxyResponse:
    return ProxyResponse(
        id=proxy.id,
        unit_id=proxy.unit_id,
        grantor_person_id=proxy.grantor_person,
        grantee_person_id=proxy.grantee_person,
        status=proxy.status.value,
        granted_at=proxy.granted_at,
        ended_at=proxy.ended_at,
    )


def _proxies(session: DbSession, clock: AppClock) -> Proxies:
    return Proxies(
        PostgresAssemblyRepository(session),
        PostgresProxyRepository(session),
        ResidentsOwners(session),
        ResidentsPeople(session),
        CommunityRulesInForce(session),
        clock,
    )


def _person(actor: Actor) -> UUID:
    """The person acting: a platform administrator has none and holds no unit."""
    if actor.person_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only a resident does this")
    return actor.person_id


def _error(error: Exception) -> HTTPException:
    if isinstance(error, (AssemblyNotFound, ProxyNotFound, GranteeNotFound)):
        return HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error))
    if isinstance(error, (NotAnOwner, NotYourProxy)):
        return HTTPException(status.HTTP_403_FORBIDDEN, detail=str(error))
    if isinstance(error, SelfProxy):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))
    return HTTPException(status.HTTP_409_CONFLICT, detail=str(error))  # refused, busy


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
            grantor_person=_person(actor),
            grantee_person=body.grantee_person_id,
            by_account=actor.account_id,
        )
    except (AssemblyNotFound, ProxyRefused, NotAnOwner, GranteeNotFound, PersonBusy) as error:
        raise _error(error) from error
    session.commit()
    return _response(granted.proxy)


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
            by_person=_person(actor),
            by_account=actor.account_id,
        )
    except (AssemblyNotFound, ProxyNotFound, NotYourProxy, ProxyRefused) as error:
        raise _error(error) from error
    session.commit()
    return _response(revoked)


@router.get("", responses=_ERRORS)
def list_proxies(
    assembly_id: UUID, actor: Member, session: DbSession, clock: AppClock
) -> list[ProxyResponse]:
    """Every proxy of the assembly for whoever convenes; the ones they granted or hold for
    anyone else."""
    person = None if actor.has(Permission.EVENTS_CONVENE) else _person(actor)
    try:
        found = _proxies(session, clock).list(
            CommunityId(actor.community_id), AssemblyId(assembly_id), person
        )
    except AssemblyNotFound as error:
        raise _error(error) from error
    return [_response(proxy) for proxy in found]
