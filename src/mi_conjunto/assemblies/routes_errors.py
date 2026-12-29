"""How every route of assemblies answers an error: one function, and the models it declares.

A refusal (403 or 409) carries a reason code; a 404 and a 422 carry a text, except the 404 of a
proxy holder, which carries its reason. The 403 of the
access to the community comes from `residents` and carries a text too, so a route that also
refuses with its own 403 declares both bodies (`OWN_FORBIDDEN`).
"""

from __future__ import annotations

from typing import Final
from uuid import UUID

from fastapi import HTTPException, status
from pydantic import BaseModel

from mi_conjunto.assemblies.application.attendance import UnitNotInAssembly
from mi_conjunto.assemblies.application.minutes import MinutesNotReady
from mi_conjunto.assemblies.application.ports import AssemblyNotFound, QuestionNotFound
from mi_conjunto.assemblies.application.proxies import ProxyNotFound
from mi_conjunto.assemblies.domain.assembly import InvalidAssembly
from mi_conjunto.assemblies.domain.attendance import InvalidCode
from mi_conjunto.assemblies.domain.proxy import SelfProxy
from mi_conjunto.assemblies.domain.question import InvalidQuestion
from mi_conjunto.assemblies.domain.refusal import AssemblyReason, Refusal
from mi_conjunto.communities.api import NoticeTooShort
from mi_conjunto.residents.api import Actor
from mi_conjunto.shared.api import DomainError, ErrorResponse

NOT_FOUND: Final = (
    AssemblyNotFound,
    MinutesNotReady,
    ProxyNotFound,
    QuestionNotFound,
    UnitNotInAssembly,
)
INVALID: Final = (InvalidAssembly, InvalidCode, InvalidQuestion, NoticeTooShort, SelfProxy)
# What a route catches: every error of the module that has an answer.
ANSWERED: Final = (Refusal, *NOT_FOUND, *INVALID)

# The refusals about who asks or the unit they ask for; any other is a conflict with the state.
FORBIDDEN: Final = frozenset(
    {
        AssemblyReason.MAY_NOT_READ,
        AssemblyReason.NOT_YOUR_UNIT,
        AssemblyReason.NOT_YOUR_PROXY,
        AssemblyReason.NOT_A_RESIDENT,
        AssemblyReason.UNIT_MAY_NOT_VOTE,
        AssemblyReason.UNIT_NOT_PRESENT,
    }
)


def _status_of(reason: AssemblyReason) -> int:
    if reason is AssemblyReason.HOLDER_NOT_FOUND:
        return status.HTTP_404_NOT_FOUND
    return status.HTTP_403_FORBIDDEN if reason in FORBIDDEN else status.HTTP_409_CONFLICT


class RefusalDetail(BaseModel):
    reason: AssemblyReason
    message: str  # English, for whoever reads the API; a screen writes its own from `reason`


class AssemblyRefusal(BaseModel):
    """The body of a 403 or a 409 that assemblies answers itself, and of a holder's 404."""

    detail: RefusalDetail


OWN_FORBIDDEN: Final[dict[int | str, dict[str, object]]] = {
    status.HTTP_403_FORBIDDEN: {
        "model": AssemblyRefusal | ErrorResponse,
        "description": (
            "A refusal of assemblies, with its reason; or, as a text, the account lacks access "
            "to the community"
        ),
    },
}


def conflict(description: str) -> dict[int | str, dict[str, object]]:
    return {status.HTTP_409_CONFLICT: {"model": AssemblyRefusal, "description": description}}


def http_error(error: DomainError) -> HTTPException:
    """The answer to an error in `ANSWERED`."""
    if isinstance(error, Refusal):
        detail = RefusalDetail(reason=error.reason, message=str(error))
        return HTTPException(_status_of(error.reason), detail=detail.model_dump(mode="json"))
    if isinstance(error, NOT_FOUND):
        return HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error))
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))


def acting_person(actor: Actor, refusal: Refusal) -> UUID:
    """The person acting. A platform administrator has none here, so they hold no unit and no
    proxy: `refusal` is raised."""
    if actor.person_id is None:
        raise refusal
    return actor.person_id
