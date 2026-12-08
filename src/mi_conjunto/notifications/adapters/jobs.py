"""Notifications on the `shared` queue: how a send becomes a job and how a job sends.

One job per recipient and channel (approved 2026-11-22). The payload carries only the
notification and person ids; the text is stored once in `notifications.notification`.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.orm import Session

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.identity.api import InvitationDirectory, active_account_email
from mi_conjunto.notifications.adapters.postgres_notifications import PostgresNotifications
from mi_conjunto.notifications.application.notify import EmailJob
from mi_conjunto.notifications.application.send_email import (
    DeliveryLog,
    EmailProvider,
    SendEmail,
    SendSlots,
)
from mi_conjunto.notifications.application.send_invitation import (
    InvitationDeliveryLog,
    InvitationEmail,
    SendInvitation,
)
from mi_conjunto.notifications.domain.send_rate import SendRate
from mi_conjunto.residents.api import PersonId, account_of
from mi_conjunto.shared.api import Clock, Job, PermanentJobError, enqueue_job

SEND_EMAIL: Final = "notifications.send_email"
MALFORMED = "The job's payload is not a notification email."


class _EmailPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    notification_id: UUID
    person_id: UUID


class SharedEmailQueue:
    """`EmailQueue` on the caller's session, already inside the community."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def enqueue(self, job: EmailJob, *, now: datetime, run_after: datetime) -> UUID:
        payload = _EmailPayload(
            notification_id=job.notification_id,
            person_id=job.person_id,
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

    def email_of(self, community_id: UUID, person_id: UUID) -> str | None:
        account_id = account_of(self._session, CommunityId(community_id), PersonId(person_id))
        if account_id is None:
            return None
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
        except ValidationError as error:
            raise PermanentJobError(MALFORMED) from error
        send = SendEmail(
            texts=PostgresNotifications(session),
            directory=_SessionDirectory(session),
            provider=self._provider,
            rate=self._rate,
            slots=self._slots,
            log=self._log,
            clock=self._clock,
            pause=self._pause,
        )
        if job.community_id is None:
            raise PermanentJobError(MALFORMED)  # a notification email always has a community
        send(
            job.id,
            EmailJob(job.community_id, payload.notification_id, payload.person_id),
        )


class _InvitationPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    invitation_id: UUID


class _IdentityInvitations:
    """`InvitationLookup` on identity's public interface, in the job's session."""

    def __init__(self, session: Session, directory: InvitationDirectory) -> None:
        self._session = session
        self._directory = directory

    def pending(self, invitation_id: UUID, at: datetime) -> InvitationEmail | None:
        found = self._directory.pending(self._session, invitation_id, at)
        if found is None:
            return None
        return InvitationEmail(
            address=found.email,
            full_name=found.full_name,
            activation_url=found.activation_url,
            expires_at=found.expires_at,
        )


class SendInvitationHandler:
    """The `JobHandler` of identity's `INVITATION_EMAIL` job (global, or a community's when
    its administrator invited) that emails an invitation's link, built once at start-up."""

    def __init__(
        self,
        *,
        directory: InvitationDirectory,
        provider: EmailProvider,
        rate: SendRate,
        slots: SendSlots,
        log: InvitationDeliveryLog,
        clock: Clock,
        pause: Callable[[timedelta], None],
    ) -> None:
        self._directory = directory
        self._provider = provider
        self._rate = rate
        self._slots = slots
        self._log = log
        self._clock = clock
        self._pause = pause

    def __call__(self, session: Session, job: Job) -> None:
        try:
            payload = _InvitationPayload.model_validate(job.payload)
        except ValidationError as error:
            raise PermanentJobError("The job's payload is not an invitation email.") from error
        SendInvitation(
            invitations=_IdentityInvitations(session, self._directory),
            provider=self._provider,
            rate=self._rate,
            slots=self._slots,
            log=self._log,
            clock=self._clock,
            pause=self._pause,
        )(job.id, payload.invitation_id)
