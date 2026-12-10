"""FastAPI endpoints of the minutes (M11.6), under an assembly.

The minutes of a closed assembly are written by a queued job, so asking for them answers 202
and the PDF is downloaded once it exists. Only the convener reads them.
"""

from __future__ import annotations

from typing import Annotated, Final
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel

from mi_conjunto.assemblies.adapters.jobs import build_minutes
from mi_conjunto.assemblies.application.minutes import MinutesNotReady
from mi_conjunto.assemblies.application.ports import AssemblyNotFound
from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.assemblies.domain.minutes import AssemblyNotClosed
from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.api import (
    COMMUNITY_ACCESS_RESPONSES,
    Actor,
    CommunityAccess,
    Permission,
)
from mi_conjunto.shared.api import AppClock, DbSession, ErrorResponse

router = APIRouter(
    prefix="/communities/{community_id}/assemblies/{assembly_id}/minutes", tags=["assemblies"]
)

Convener = Annotated[Actor, CommunityAccess(Permission.EVENTS_CONVENE)]

_NOT_FOUND: Final[dict[int | str, dict[str, object]]] = {
    **COMMUNITY_ACCESS_RESPONSES,
    status.HTTP_404_NOT_FOUND: {
        "model": ErrorResponse,
        "description": "No such assembly, or its minutes are not written yet",
    },
}


class MinutesRequested(BaseModel):
    ready: bool  # `true`: already written, download them


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        **_NOT_FOUND,
        status.HTTP_200_OK: {
            "model": MinutesRequested,
            "description": "The minutes already exist: download them",
        },
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "The assembly has not closed",
        },
    },
)
def request_minutes(
    assembly_id: UUID, actor: Convener, session: DbSession, clock: AppClock, response: Response
) -> MinutesRequested:
    """Queues the minutes of a closed assembly (202), or answers 200 `ready` if they exist."""
    try:
        ready = build_minutes(session, clock).request(
            CommunityId(actor.community_id), AssemblyId(assembly_id)
        )
    except AssemblyNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except AssemblyNotClosed as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    session.commit()
    if ready:
        response.status_code = status.HTTP_200_OK
    return MinutesRequested(ready=ready)


@router.get(
    "",
    responses={
        **_NOT_FOUND,
        status.HTTP_200_OK: {"content": {"application/pdf": {}}, "description": "The PDF"},
    },
    response_class=Response,
)
def download_minutes(
    assembly_id: UUID, actor: Convener, session: DbSession, clock: AppClock
) -> Response:
    """The PDF of the minutes; 404 until the queued job has written it. Only the convener
    reads it: it prints each unit's vote on an open ballot, which residents do not see."""
    try:
        found = build_minutes(session, clock).get(
            CommunityId(actor.community_id), AssemblyId(assembly_id)
        )
    except (AssemblyNotFound, MinutesNotReady) as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    return Response(
        content=found.content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="acta.pdf"',
            "ETag": f'"{found.sha256}"',
            "Cache-Control": "private, no-store",
        },
    )
