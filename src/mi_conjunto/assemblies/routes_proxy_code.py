"""FastAPI endpoints of a resident's own proxy code (B2): what they give an owner to be named
their proxy holder. It belongs to the person in the community, not to one assembly."""

from __future__ import annotations

from typing import Annotated, Final
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from mi_conjunto.assemblies.adapters.postgres_repositories import PostgresProxyCodeRepository
from mi_conjunto.assemblies.application.proxy_codes import NotAResident, ProxyCodes
from mi_conjunto.assemblies.routes_errors import (
    ANSWERED,
    OWN_FORBIDDEN,
    acting_person,
    http_error,
)
from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.api import COMMUNITY_ACCESS_RESPONSES, Actor, CommunityAccess
from mi_conjunto.shared.api import AppClock, DbSession

router = APIRouter(prefix="/communities/{community_id}/proxy-code", tags=["assemblies"])

Member = Annotated[Actor, CommunityAccess()]

_ERRORS: Final[dict[int | str, dict[str, object]]] = {
    **COMMUNITY_ACCESS_RESPONSES,
    **OWN_FORBIDDEN,
}


class ProxyCodeResponse(BaseModel):
    code: str | None  # 8 characters with no space; `null` when they have none that serves


class NewProxyCodeResponse(BaseModel):
    code: str


def _resident(actor: Actor) -> UUID:
    """The person asking, who must be related to some unit: staff alone hold no proxies."""
    if not actor.relations:
        raise NotAResident
    return acting_person(actor, NotAResident())


def _codes(session: DbSession, clock: AppClock) -> ProxyCodes:
    return ProxyCodes(PostgresProxyCodeRepository(session), clock)


@router.get("", responses=_ERRORS)
def my_proxy_code(actor: Member, session: DbSession, clock: AppClock) -> ProxyCodeResponse:
    """The caller's code while it serves, or `null`: reading creates none. A code serves for one
    proxy, and ends when an assembly of the community opens. 403 for someone related to no unit."""
    try:
        person = _resident(actor)
    except ANSWERED as error:
        raise http_error(error) from error
    return ProxyCodeResponse(
        code=_codes(session, clock).of(CommunityId(actor.community_id), person)
    )


@router.post("", responses=_ERRORS)
def change_my_proxy_code(
    actor: Member, session: DbSession, clock: AppClock
) -> NewProxyCodeResponse:
    """Creates the caller's code, for one proxy, or changes it for another: the earlier one stops
    working. The proxies already granted stay."""
    try:
        person = _resident(actor)
    except ANSWERED as error:
        raise http_error(error) from error
    code = _codes(session, clock).change(CommunityId(actor.community_id), person)
    session.commit()
    return NewProxyCodeResponse(code=code)
