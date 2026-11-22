"""Notifications on the `shared` queue: how a send becomes a job and how a job sends.

One job per recipient and channel (approved 2026-11-22). The payload carries the message text,
which lives in `shared.job` (the job worker role never reads `payload`).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.orm import Session

from mi_conjunto.identity.api import active_account_email
from mi_conjunto.notifications.application.notify import EmailJob
from mi_conjunto.notifications.application.send_email import (
    DeliveryLog,
    EmailProvider,
    SendEmail,
    SendSlots,
)
from mi_conjunto.notifications.domain.notification import InvalidMessage, Message
from mi_conjunto.notifications.domain.send_rate import SendRate
from mi_conjunto.shared.api import Clock, Job, PermanentJobError, enqueue_job

SEND_EMAIL: Final = "notifications.send_email"
MALFORMED = "The job's payload is not a notification email."


class _EmailPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    notification_id: UUID
    account_id: UUID
    subject: str
    body: str


class SharedEmailQueue:
    """`EmailQueue` on the caller's session, already inside the community."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def enqueue(self, job: EmailJob, *, now: datetime, run_after: datetime) -> UUID:
        payload = _EmailPayload(
            notification_id=job.notification_id,
            account_id=job.account_id,
            subject=job.message.subject,
            body=job.message.body,
        )
        return enqueue_job(
            self._session,
            community_id=job.community_id,
            kind=SEND_EMAIL,
            payload=payload.model_dump(mode="json"),
            now=now,
            run_after=run_after,
        )


class _SessionDirectory:
    def __init__(self, session: Session) -> None:
        self._session = session

    def email_of(self, account_id: UUID) -> str | None:
        return active_account_email(self._session, account_id)


class SendEmailHandler:
    """The `JobHandler` of `SEND_EMAIL`, built once at start-up."""

    def __init__(
        self,
        *,
        provider: EmailProvider,
        rate: SendRate,
        slots: SendSlots,
        log: DeliveryLog,
        clock: Clock,
        pause: Callable[[timedelta], None],
    ) -> None:
        self._provider = provider
        self._rate = rate
        self._slots = slots
        self._log = log
        self._clock = clock
        self._pause = pause

    def __call__(self, session: Session, job: Job) -> None:
        try:
            payload = _EmailPayload.model_validate(job.payload)
            message = Message(payload.subject, payload.body)
        except (ValidationError, InvalidMessage) as error:
            raise PermanentJobError(MALFORMED) from error
        send = SendEmail(
            directory=_SessionDirectory(session),
            provider=self._provider,
            rate=self._rate,
            slots=self._slots,
            log=self._log,
            clock=self._clock,
            pause=self._pause,
        )
        send(
            job.id,
            EmailJob(job.community_id, payload.notification_id, payload.account_id, message),
        )
