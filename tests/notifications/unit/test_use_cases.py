"""Notify and SendEmail with fake ports: the order of effects and how each failure ends."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from mi_conjunto.notifications.application.notify import EmailJob, Notify
from mi_conjunto.notifications.application.send_email import (
    SendEmail,
)
from mi_conjunto.notifications.domain.notification import (
    Delivery,
    DeliveryResult,
    InvalidMessage,
    Message,
    ProviderRejected,
    ProviderThrottled,
    ProviderUnavailable,
)
from mi_conjunto.notifications.domain.send_rate import MAX_WAIT, SendRate
from mi_conjunto.shared.api import ManualClock, PermanentJobError, RetryJobLater

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
COMMUNITY = uuid4()
MESSAGE = Message("Convocatoria", "Asamblea el sábado.")


@dataclass
class FakeStore:
    saved: dict[tuple[UUID, UUID], Message] = field(default_factory=dict)

    def save(
        self, community_id: UUID, notification_id: UUID, message: Message, now: datetime
    ) -> None:
        self.saved[(community_id, notification_id)] = message

    def message_of(self, community_id: UUID, notification_id: UUID) -> Message | None:
        return self.saved.get((community_id, notification_id))


@dataclass
class FakeQueue:
    jobs: list[tuple[EmailJob, datetime, datetime]] = field(default_factory=list)

    def enqueue(self, job: EmailJob, *, now: datetime, run_after: datetime) -> UUID:
        self.jobs.append((job, now, run_after))
        return uuid4()


def test_notify_needs_a_recipient() -> None:
    store = FakeStore()
    with pytest.raises(InvalidMessage):
        Notify(store, FakeQueue(), ManualClock(NOW))(COMMUNITY, [], MESSAGE)
    assert store.saved == {}


@dataclass
class FakeProvider:
    error: Exception | None = None
    sent: list[tuple[UUID, str]] = field(default_factory=list)
    name: str = "fake"

    def send(self, *, idempotency_key: UUID, to: str, subject: str, body: str) -> None:
        if self.error is not None:
            raise self.error
        self.sent.append((idempotency_key, to))


@dataclass
class FakeSlots:
    ahead: timedelta = timedelta(0)

    def reserve(self, provider: str, rate: SendRate, now: datetime) -> datetime:
        return now + self.ahead


@dataclass
class FakeLog:
    deliveries: list[Delivery] = field(default_factory=list)

    def record(self, delivery: Delivery) -> None:
        self.deliveries.append(delivery)


class Directory:
    def __init__(self, addresses: dict[UUID, str]) -> None:
        self._addresses = addresses

    def email_of(self, community_id: UUID, person_id: UUID) -> str | None:
        return self._addresses.get(person_id)


ACCOUNT = uuid4()
JOB = uuid4()
EMAIL_JOB = EmailJob(COMMUNITY, uuid4(), ACCOUNT)
TEXTS = FakeStore({(COMMUNITY, EMAIL_JOB.notification_id): MESSAGE})


def make_send(
    provider: FakeProvider,
    log: FakeLog,
    *,
    slots: FakeSlots | None = None,
    pauses: list[timedelta] | None = None,
    addresses: dict[UUID, str] | None = None,
    texts: FakeStore = TEXTS,
) -> SendEmail:
    return SendEmail(
        texts=texts,
        directory=Directory({ACCOUNT: "ana@example.com"} if addresses is None else addresses),
        provider=provider,
        rate=SendRate(10),
        slots=slots or FakeSlots(),
        log=log,
        clock=ManualClock(NOW),
        pause=(pauses if pauses is not None else []).append,
    )


def test_a_far_slot_gives_the_job_back_to_the_queue_without_sending() -> None:
    provider, log = FakeProvider(), FakeLog()
    far = MAX_WAIT + timedelta(seconds=1)
    with pytest.raises(RetryJobLater) as raised:
        make_send(provider, log, slots=FakeSlots(far))(JOB, EMAIL_JOB)
    assert raised.value.after == far
    assert provider.sent == [] and log.deliveries == []


def test_a_rejected_address_fails_for_good_and_is_logged() -> None:
    log = FakeLog()
    with pytest.raises(PermanentJobError, match="invalid"):
        make_send(FakeProvider(ProviderRejected("invalid address")), log)(JOB, EMAIL_JOB)
    assert [d.result for d in log.deliveries] == [DeliveryResult.REJECTED]


def test_a_throttled_send_is_retried_after_the_providers_delay() -> None:
    log = FakeLog()
    with pytest.raises(RetryJobLater) as raised:
        make_send(FakeProvider(ProviderThrottled(timedelta(seconds=7))), log)(JOB, EMAIL_JOB)
    assert raised.value.after == timedelta(seconds=7)
    assert log.deliveries == []


def test_a_provider_down_is_a_transient_failure_and_logs_nothing() -> None:
    log = FakeLog()
    with pytest.raises(ProviderUnavailable):
        make_send(FakeProvider(ProviderUnavailable()), log)(JOB, EMAIL_JOB)
    assert log.deliveries == []
