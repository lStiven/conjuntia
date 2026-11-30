"""Send the email of one invitation: the work of one global job.

The job carries only the invitation's id. The address and the link come from identity at the
moment of sending, so a replaced, used or expired invitation sends nothing, and no token rests
in the queue. Same order of effects as `SendEmail`: the provider gets the job id as its
idempotency key, then the delivery log is written, then the job commits.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, Protocol
from uuid import UUID
from zoneinfo import ZoneInfo

from mi_conjunto.notifications.application.send_email import EmailProvider, SendSlots
from mi_conjunto.notifications.domain.notification import (
    DeliveryResult,
    InvalidMessage,
    InvitationDelivery,
    Message,
    ProviderRejected,
    ProviderThrottled,
)
from mi_conjunto.notifications.domain.send_rate import Postpone, SendRate, before_sending
from mi_conjunto.shared.api import Clock, PermanentJobError, RetryJobLater

NO_OPEN_INVITATION = "The invitation is no longer open (used, replaced or expired)."
SUBJECT = "Te invitaron a Mi Conjunto"


@dataclass(frozen=True, slots=True)
class InvitationEmail:
    address: str
    full_name: str
    activation_url: str
    expires_at: datetime


class InvitationLookup(Protocol):
    def pending(self, invitation_id: UUID, at: datetime) -> InvitationEmail | None: ...


class InvitationDeliveryLog(Protocol):
    def record_invitation(self, delivery: InvitationDelivery) -> None: ...


# The residents are in Colombia (no daylight saving). Until a community has its own time zone,
# every deadline a person reads is written in this one (approved 2026-11-30).
LOCAL_ZONE: Final = ZoneInfo("America/Bogota")
_MONTHS: Final = (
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
)


def local_deadline(instant: datetime) -> str:
    """`4 de marzo de 2026 a las 10:00 (hora de Colombia)`, independent of the server's locale."""
    local = instant.astimezone(LOCAL_ZONE)
    return (
        f"{local.day} de {_MONTHS[local.month - 1]} de {local.year} "
        f"a las {local:%H:%M} (hora de Colombia)"
    )


def invitation_message(email: InvitationEmail) -> Message:
    expires = local_deadline(email.expires_at)
    return Message(
        SUBJECT,
        f"Hola {email.full_name},\n\n"
        "Te invitaron a crear tu cuenta en Mi Conjunto. Para elegir tu contraseña abre este "
        f"enlace:\n\n{email.activation_url}\n\n"
        f"El enlace sirve una sola vez y vence el {expires}. "
        "Si no esperabas este correo, puedes ignorarlo.\n",
    )


class SendInvitation:
    def __init__(
        self,
        *,
        invitations: InvitationLookup,
        provider: EmailProvider,
        rate: SendRate,
        slots: SendSlots,
        log: InvitationDeliveryLog,
        clock: Clock,
        pause: Callable[[timedelta], None],
    ) -> None:
        self._invitations = invitations
        self._provider = provider
        self._rate = rate
        self._slots = slots
        self._log = log
        self._clock = clock
        self._pause = pause

    def __call__(self, job_id: UUID, invitation_id: UUID) -> None:
        now = self._clock.now()
        email = self._invitations.pending(invitation_id, now)
        if email is None:
            self._record(job_id, invitation_id, DeliveryResult.REJECTED)
            raise PermanentJobError(NO_OPEN_INVITATION)
        try:
            message = invitation_message(email)
        except InvalidMessage as error:
            self._record(job_id, invitation_id, DeliveryResult.REJECTED)
            raise PermanentJobError("The invitation's text is not a valid message.") from error
        decision = before_sending(self._slots.reserve(self._provider.name, self._rate, now), now)
        if isinstance(decision, Postpone):
            raise RetryJobLater(decision.delay, "Waiting for a send slot of the provider.")
        self._pause(decision.delay)
        try:
            self._provider.send(
                idempotency_key=job_id,
                to=email.address,
                subject=message.subject,
                body=message.body,
            )
        except ProviderRejected as error:
            self._record(job_id, invitation_id, DeliveryResult.REJECTED)
            raise PermanentJobError(str(error)) from error
        except ProviderThrottled as error:
            raise RetryJobLater(error.after, "The provider asked to wait.") from error
        self._record(job_id, invitation_id, DeliveryResult.SENT)

    def _record(self, job_id: UUID, invitation_id: UUID, result: DeliveryResult) -> None:
        self._log.record_invitation(
            InvitationDelivery(
                invitation_id=invitation_id, result=result, at=self._clock.now(), job_id=job_id
            )
        )


__all__ = ["InvitationDeliveryLog", "InvitationEmail", "InvitationLookup", "SendInvitation"]
