"""Send one queued email: the work of one job, run by the `shared` worker.

A failed write to the delivery log fails the attempt even after the provider accepted
(approved 2026-11-22: the log is mandatory, so it is always complete); the retry is harmless
because the provider ignores the repeated key.

Order of effects, so that an interrupted attempt never makes anyone receive it twice: the
provider gets the job id as its idempotency key (approved 2026-11-22), then the delivery log
is written (same key, so a rewrite is harmless), then the job commits. An attempt that died
after sending runs again and the provider ignores the repeated key.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from mi_conjunto.notifications.application.notify import EmailJob
from mi_conjunto.notifications.domain.notification import (
    Channel,
    Delivery,
    DeliveryResult,
    Message,
    ProviderRejected,
    ProviderThrottled,
)
from mi_conjunto.notifications.domain.send_rate import Postpone, SendRate, before_sending
from mi_conjunto.shared.api import Clock, PermanentJobError, RetryJobLater

NO_ACTIVE_ACCOUNT = "The recipient has no active account."
NO_NOTIFICATION = "The job names a notification that does not exist in its community."


class NotificationTexts(Protocol):
    def message_of(self, community_id: UUID, notification_id: UUID) -> Message | None: ...


class RecipientDirectory(Protocol):
    def email_of(self, community_id: UUID, person_id: UUID) -> str | None:
        """The address of the person's active account; `None` if the person has no account
        (a minor, someone not invited yet) or it is disabled."""
        ...


class EmailProvider(Protocol):
    @property
    def name(self) -> str: ...

    def send(self, *, idempotency_key: UUID, to: str, subject: str, body: str) -> None:
        """Raises `ProviderRejected`, `ProviderThrottled` or `ProviderUnavailable`.

        A second call with the same key does not send again."""
        ...


class SendSlots(Protocol):
    def reserve(self, provider: str, rate: SendRate, now: datetime) -> datetime:
        """The instant this send may happen, `rate.interval` after the previous reservation;
        committed on its own, so concurrent workers never share a slot."""
        ...


class DeliveryLog(Protocol):
    def record(self, delivery: Delivery) -> None: ...


class SendEmail:
    def __init__(
        self,
        *,
        texts: NotificationTexts,
        directory: RecipientDirectory,
        provider: EmailProvider,
        rate: SendRate,
        slots: SendSlots,
        log: DeliveryLog,
        clock: Clock,
        pause: Callable[[timedelta], None],
    ) -> None:
        self._texts = texts
        self._directory = directory
        self._provider = provider
        self._rate = rate
        self._slots = slots
        self._log = log
        self._clock = clock
        self._pause = pause

    def __call__(self, job_id: UUID, email: EmailJob) -> None:
        message = self._texts.message_of(email.community_id, email.notification_id)
        if message is None:
            raise PermanentJobError(NO_NOTIFICATION)
        address = self._directory.email_of(email.community_id, email.person_id)
        if address is None:
            self._record(job_id, email, DeliveryResult.REJECTED)
            raise PermanentJobError(NO_ACTIVE_ACCOUNT)
        now = self._clock.now()
        decision = before_sending(self._slots.reserve(self._provider.name, self._rate, now), now)
        if isinstance(decision, Postpone):
            raise RetryJobLater(decision.delay, "Waiting for a send slot of the provider.")
        self._pause(decision.delay)
        try:
            self._provider.send(
                idempotency_key=job_id,
                to=address,
                subject=message.subject,
                body=message.body,
            )
        except ProviderRejected as error:
            self._record(job_id, email, DeliveryResult.REJECTED)
            raise PermanentJobError(str(error)) from error
        except ProviderThrottled as error:
            raise RetryJobLater(error.after, "The provider asked to wait.") from error
        self._record(job_id, email, DeliveryResult.SENT)

    def _record(self, job_id: UUID, email: EmailJob, result: DeliveryResult) -> None:
        self._log.record(
            Delivery(
                community_id=email.community_id,
                notification_id=email.notification_id,
                person_id=email.person_id,
                channel=Channel.EMAIL,
                result=result,
                at=self._clock.now(),
                job_id=job_id,
            )
        )
