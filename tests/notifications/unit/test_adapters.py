"""The simulated email provider and the job handler's payload check, without a database."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from mi_conjunto.notifications.adapters.jobs import MALFORMED, SEND_EMAIL, SendEmailHandler
from mi_conjunto.notifications.adapters.simulated_email import SimulatedEmailProvider
from mi_conjunto.notifications.domain.notification import (
    Delivery,
    ProviderRejected,
    ProviderThrottled,
)
from mi_conjunto.notifications.domain.send_rate import SendRate
from mi_conjunto.shared.api import Job, ManualClock, PermanentJobError

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)


def provider(clock: ManualClock, per_second: int = 2) -> SimulatedEmailProvider:
    return SimulatedEmailProvider(per_second=per_second, now=clock.now)


def test_it_throttles_beyond_its_per_second_limit() -> None:
    clock = ManualClock(NOW)
    email = provider(clock, per_second=2)
    for _ in range(2):
        email.send(idempotency_key=uuid4(), to="ana@example.com", subject="s", body="b")
    clock.advance(timedelta(milliseconds=400))
    with pytest.raises(ProviderThrottled) as raised:
        email.send(idempotency_key=uuid4(), to="ana@example.com", subject="s", body="b")
    assert raised.value.after == timedelta(milliseconds=600)
    clock.advance(timedelta(milliseconds=600))
    email.send(idempotency_key=uuid4(), to="ana@example.com", subject="s", body="b")
    assert len(email.accepted()) == 3


def test_it_rejects_an_invalid_address_without_quoting_it() -> None:
    with pytest.raises(ProviderRejected) as raised:
        provider(ManualClock(NOW)).send(
            idempotency_key=uuid4(), to="not-an-address", subject="s", body="b"
        )
    assert "not-an-address" not in str(raised.value)


class Unreachable:
    """A malformed job never reserves a slot nor writes the log."""

    def reserve(self, provider: str, rate: SendRate, now: datetime) -> datetime:
        raise AssertionError("reached")

    def record(self, delivery: Delivery) -> None:
        raise AssertionError("reached")


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"notification_id": "x", "person_id": "y"},
        {"notification_id": str(uuid4())},
        {"notification_id": str(uuid4()), "person_id": str(uuid4()), "subject": "s"},
    ],
)
def test_a_malformed_payload_fails_for_good(payload: dict[str, object]) -> None:
    clock = ManualClock(NOW)
    handler = SendEmailHandler(
        provider=provider(clock),
        rate=SendRate(2),
        slots=Unreachable(),
        log=Unreachable(),
        clock=clock,
        pause=lambda _: None,
    )
    job = Job(uuid4(), uuid4(), SEND_EMAIL, payload, 1)
    with pytest.raises(PermanentJobError, match=MALFORMED):
        handler(cast("Session", None), job)
