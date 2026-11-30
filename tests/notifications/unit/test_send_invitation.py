"""Sending an invitation's email: the branches a happy path never reaches, with fake ports."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from mi_conjunto.notifications.application.send_invitation import (
    NO_OPEN_INVITATION,
    SUBJECT,
    InvitationEmail,
    SendInvitation,
    invitation_message,
    local_deadline,
)
from mi_conjunto.notifications.domain.notification import (
    DeliveryResult,
    InvitationDelivery,
    ProviderRejected,
    ProviderThrottled,
)
from mi_conjunto.notifications.domain.send_rate import SendRate
from mi_conjunto.shared.api import ManualClock, PermanentJobError, RetryJobLater

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
EMAIL = InvitationEmail(
    address="bea@example.com",
    full_name="Bea Ruiz",
    activation_url="https://app.example.com/activate#token=abc",
    expires_at=NOW + timedelta(hours=72),
)


class Lookup:
    def __init__(self, email: InvitationEmail | None) -> None:
        self.email = email

    def pending(self, invitation_id: UUID, at: datetime) -> InvitationEmail | None:
        return self.email


class Provider:
    name = "fake"

    def __init__(self, failure: Exception | None = None) -> None:
        self.failure = failure
        self.sent: list[tuple[UUID, str]] = []

    def send(self, *, idempotency_key: UUID, to: str, subject: str, body: str) -> None:
        if self.failure:
            raise self.failure
        self.sent.append((idempotency_key, to))


class Slots:
    def __init__(self, delay: timedelta = timedelta(0)) -> None:
        self.delay = delay

    def reserve(self, provider: str, rate: SendRate, now: datetime) -> datetime:
        return now + self.delay


class Log:
    def __init__(self) -> None:
        self.lines: list[InvitationDelivery] = []

    def record_invitation(self, delivery: InvitationDelivery) -> None:
        self.lines.append(delivery)


def build(
    email: InvitationEmail | None = EMAIL,
    provider: Provider | None = None,
    slots: Slots | None = None,
    log: Log | None = None,
    pauses: list[timedelta] | None = None,
) -> SendInvitation:
    return SendInvitation(
        invitations=Lookup(email),
        provider=provider or Provider(),
        rate=SendRate(10),
        slots=slots or Slots(),
        log=log or Log(),
        clock=ManualClock(NOW),
        pause=(pauses if pauses is not None else []).append,
    )


def test_the_message_is_in_spanish_and_carries_the_link_and_the_deadline() -> None:
    message = invitation_message(EMAIL)

    assert message.subject == SUBJECT
    assert "Hola Bea Ruiz" in message.body
    assert EMAIL.activation_url in message.body
    # 15:00 UTC is 10:00 in Colombia (UTC-5).
    assert "vence el 4 de marzo de 2026 a las 10:00 (hora de Colombia)" in message.body


@pytest.mark.parametrize(
    ("instant", "written"),
    [
        # 01:00 UTC is still the evening before in Colombia.
        (datetime(2026, 3, 5, 1, tzinfo=UTC), "4 de marzo de 2026 a las 20:00 (hora de Colombia)"),
        (
            datetime(2026, 12, 31, 23, 59, tzinfo=UTC),
            "31 de diciembre de 2026 a las 18:59 (hora de Colombia)",
        ),
        (
            datetime(2027, 1, 1, 4, 59, tzinfo=UTC),
            "31 de diciembre de 2026 a las 23:59 (hora de Colombia)",
        ),
    ],
)
def test_a_deadline_is_written_in_colombian_time(instant: datetime, written: str) -> None:
    assert local_deadline(instant) == written


def test_it_sends_with_the_job_id_as_the_idempotency_key_and_logs_it() -> None:
    provider, log = Provider(), Log()
    job_id, invitation_id = uuid4(), uuid4()

    build(provider=provider, log=log)(job_id, invitation_id)

    assert provider.sent == [(job_id, "bea@example.com")]
    assert [(d.invitation_id, d.result, d.job_id) for d in log.lines] == [
        (invitation_id, DeliveryResult.SENT, job_id)
    ]


def test_a_closed_invitation_fails_for_good_and_is_logged_as_rejected() -> None:
    provider, log = Provider(), Log()
    with pytest.raises(PermanentJobError, match=re.escape(NO_OPEN_INVITATION)):
        build(email=None, provider=provider, log=log)(uuid4(), uuid4())
    assert provider.sent == []
    assert [d.result for d in log.lines] == [DeliveryResult.REJECTED]


def test_a_name_that_makes_an_invalid_message_fails_for_good() -> None:
    bad = InvitationEmail(
        address="bea@example.com",
        full_name="Bea\x00",  # a control character: the message refuses it
        activation_url=EMAIL.activation_url,
        expires_at=EMAIL.expires_at,
    )
    provider, log = Provider(), Log()
    with pytest.raises(PermanentJobError, match="not a valid message"):
        build(email=bad, provider=provider, log=log)(uuid4(), uuid4())
    assert provider.sent == []
    assert [d.result for d in log.lines] == [DeliveryResult.REJECTED]


def test_a_rejected_address_fails_for_good_and_is_logged_as_rejected() -> None:
    log = Log()
    with pytest.raises(PermanentJobError):
        build(provider=Provider(ProviderRejected("invalid address")), log=log)(uuid4(), uuid4())
    assert [d.result for d in log.lines] == [DeliveryResult.REJECTED]


def test_a_throttled_provider_retries_later_without_logging() -> None:
    log = Log()
    with pytest.raises(RetryJobLater) as caught:
        build(provider=Provider(ProviderThrottled(timedelta(seconds=7))), log=log)(uuid4(), uuid4())
    assert caught.value.after == timedelta(seconds=7)
    assert log.lines == []


def test_a_slot_far_ahead_gives_the_job_back_and_a_near_one_is_waited_for() -> None:
    provider, pauses = Provider(), []
    with pytest.raises(RetryJobLater):
        build(provider=provider, slots=Slots(timedelta(seconds=30)))(uuid4(), uuid4())
    assert provider.sent == []

    build(provider=provider, slots=Slots(timedelta(milliseconds=500)), pauses=pauses)(
        uuid4(), uuid4()
    )
    assert pauses == [timedelta(milliseconds=500)]
    assert len(provider.sent) == 1


def test_a_delivery_time_must_have_a_timezone() -> None:
    with pytest.raises(ValueError, match="timezone"):
        InvitationDelivery(uuid4(), DeliveryResult.SENT, datetime(2026, 3, 1, tzinfo=None), uuid4())  # noqa: DTZ001
