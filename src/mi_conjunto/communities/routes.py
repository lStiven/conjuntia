"""FastAPI endpoints of communities."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from mi_conjunto.communities.adapters.postgres_repository import PostgresCommunityRepository
from mi_conjunto.communities.application.register_community import (
    NitAlreadyRegistered,
    RegisterCommunity,
    RegisterCommunityCommand,
)
from mi_conjunto.communities.domain.community import InvalidCommunity
from mi_conjunto.communities.domain.nit import InvalidNit
from mi_conjunto.identity.api import PlatformAdministratorId
from mi_conjunto.shared.api import AppClock, DbSession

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


@router.post("", status_code=status.HTTP_201_CREATED)
def register_community(
    body: RegisterCommunityRequest,
    _: PlatformAdministratorId,
    session: DbSession,
    clock: AppClock,
) -> CommunityResponse:
    """Only the platform administrator creates a community (module rule)."""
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
    return CommunityResponse(
        id=community.id,
        name=community.name,
        nit=str(community.nit),
        city=community.city,
        address=community.address,
        created_at=community.created_at,
    )
