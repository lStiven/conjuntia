"""What notifications does when another module publishes an event (wired in `main.py`).

The text is fixed Spanish, like the invitation's; the dates are written in Colombian time
(`America/Bogota`, the same decision as the invitation, until a community has its own zone).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Final
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from mi_conjunto.notifications.adapters.jobs import SharedEmailQueue
from mi_conjunto.notifications.adapters.postgres_notifications import PostgresNotifications
from mi_conjunto.notifications.application.notify import Notify
from mi_conjunto.notifications.domain.notification import Message
from mi_conjunto.residents.api import LeaseEnding, LeaseNotRenewing
from mi_conjunto.shared.api import Clock

BOGOTA: Final = ZoneInfo("America/Bogota")
_ONE_MICROSECOND: Final = timedelta(microseconds=1)
_MONTHS: Final = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
]


def _day(at: datetime) -> str:
    local = at.astimezone(BOGOTA)
    return f"{local.day} de {_MONTHS[local.month - 1]} de {local.year}"


class NoticeOfLeaseEnding:
    """`LeaseEnding` reaction: the owners are asked to confirm the renewal and the tenant is
    told when the lease ends (approved 2026-12-04; tenant included 2026-12-08). Runs in the
    expiry job's transaction, inside the community. Nothing renews by itself."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def __call__(self, session: Session, event: LeaseEnding) -> None:
        notify = Notify(PostgresNotifications(session), SharedEmailQueue(session), self._clock)
        end = _day(event.ends_at - _ONE_MICROSECOND)
        if event.owner_ids and not event.not_renewing:
            notify(
                event.community_id,
                event.owner_ids,
                Message(
                    "Confirme la renovación del arriendo de su unidad",
                    (
                        f"El arriendo de su unidad termina el {end}. Si desea renovarlo, "
                        "extienda la fecha de fin; si no, márquelo como «no se renueva». "
                        "Si no hace nada, el arriendo terminará en esa fecha, con el acceso "
                        "del arrendatario y de su hogar, sus autorizaciones y sus reservas "
                        "futuras. Nada se renueva solo."
                    ),
                ),
            )
        decision = (
            "El propietario indicó que no se renovará."
            if event.not_renewing
            else "El propietario decide si se renueva; si no se confirma, termina en esa fecha."
        )
        notify(
            event.community_id,
            [event.tenant_id],
            Message(
                "Su contrato de arriendo está por terminar",
                (
                    f"Su contrato de arriendo termina el {end}. {decision} "
                    "Al terminar, usted y su hogar dejan de tener acceso al conjunto."
                ),
            ),
        )


class NoticeOfNotRenewing:
    """`LeaseNotRenewing` reaction: the tenant is told the moment the owner decides not to
    renew (author, 2026-12-08). Runs in the owner's request, inside the community."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def __call__(self, session: Session, event: LeaseNotRenewing) -> None:
        notify = Notify(PostgresNotifications(session), SharedEmailQueue(session), self._clock)
        notify(
            event.community_id,
            [event.tenant_id],
            Message(
                "Su contrato de arriendo no se renovará",
                (
                    "El propietario indicó que su contrato de arriendo no se renovará. "
                    f"Termina el {_day(event.ends_at - _ONE_MICROSECOND)}. "
                    "Ese día usted y su hogar dejan de tener acceso al conjunto."
                ),
            ),
        )
