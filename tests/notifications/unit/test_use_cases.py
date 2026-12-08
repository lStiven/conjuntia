"""Notify and SendEmail with fake ports: the order of effects and how each failure ends."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from mi_conjunto.notifications.application.notify import ORDER_STEP, EmailJob, Notify
from mi_conjunto.notifications.application.send_email import (
    NO_ACTIVE_ACCOUNT,
    NO_NOTIFICATION,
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


def test_notify_queues_one_job_per_recipient_in_the_order_given() -> None:
    store, queue = FakeStore(), FakeQueue()
    recipients = [uuid4() for _ in range(3)]
    notification_id = Notify(store, queue, ManualClock(NOW))(COMMUNITY, recipients, MESSAGE)

    assert store.saved == {(COMMUNITY, notification_id): MESSAGE}  # the text, once

    assert [job.person_id for job, _, _ in queue.jobs] == recipients
    assert [run_after for _, _, run_after in queue.jobs] == [
        NOW,
        NOW + ORDER_STEP,
        NOW + 2 * ORDER_STEP,
    ]
    assert {job.notification_id for job, _, _ in queue.jobs} == {notification_id}
    assert {job.community_id for job, _, _ in queue.jobs} == {COMMUNITY}
    assert {now for _, now, _ in queue.jobs} == {NOW}


def test_notify_never_queues_the_same_recipient_twice() -> None:
    queue = FakeQueue()
    a, b = uuid4(), uuid4()
    Notify(FakeStore(), queue, ManualClock(NOW))(COMMUNITY, [a, b, a], MESSAGE)
    assert [job.person_id for job, _, _ in queue.jobs] == [a, b]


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


def test_a_send_uses_the_job_id_as_idempotency_key_and_logs_it() -> None:
    provider, log = FakeProvider(), FakeLog()
    make_send(provider, log)(JOB, EMAIL_JOB)

    assert provider.sent == [(JOB, "ana@example.com")]
    [delivery] = log.deliveries
    assert (delivery.result, delivery.job_id, delivery.person_id) == (
        DeliveryResult.SENT,
        JOB,
        ACCOUNT,
    )
    assert delivery.notification_id == EMAIL_JOB.notification_id


def test_a_send_waits_for_a_near_slot() -> None:
    provider, pauses = FakeProvider(), list[timedelta]()
    make_send(provider, FakeLog(), slots=FakeSlots(timedelta(milliseconds=300)), pauses=pauses)(
        JOB, EMAIL_JOB
    )
    assert pauses == [timedelta(milliseconds=300)]
    assert provider.sent


def test_a_far_slot_gives_the_job_back_to_the_queue_without_sending() -> None:
    provider, log = FakeProvider(), FakeLog()
    far = MAX_WAIT + timedelta(seconds=1)
    with pytest.raises(RetryJobLater) as raised:
        make_send(provider, log, slots=FakeSlots(far))(JOB, EMAIL_JOB)
    assert raised.value.after == far
    assert provider.sent == [] and log.deliveries == []


def test_no_active_account_is_rejected_for_good_and_logged() -> None:
    provider, log = FakeProvider(), FakeLog()
    with pytest.raises(PermanentJobError, match=NO_ACTIVE_ACCOUNT):
        make_send(provider, log, addresses={})(JOB, EMAIL_JOB)
    assert provider.sent == []
    assert [d.result for d in log.deliveries] == [DeliveryResult.REJECTED]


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


def test_a_job_whose_notification_is_missing_fails_for_good_without_sending() -> None:
    provider, log = FakeProvider(), FakeLog()
    with pytest.raises(PermanentJobError, match=NO_NOTIFICATION):
        make_send(provider, log, texts=FakeStore())(JOB, EMAIL_JOB)
    assert provider.sent == [] and log.deliveries == []


def test_the_provider_gets_the_stored_text() -> None:
    sent: list[tuple[str, str]] = []

    class Recording(FakeProvider):
        def send(self, *, idempotency_key: UUID, to: str, subject: str, body: str) -> None:
            sent.append((subject, body))

    make_send(Recording(), FakeLog())(JOB, EMAIL_JOB)
    assert sent == [(MESSAGE.subject, MESSAGE.body)]
