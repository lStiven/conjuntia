"""The message, the delivery and the send rate: pure rules, no I/O."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from mi_conjunto.notifications.domain.notification import (
    BODY_MAX_LENGTH,
    SUBJECT_MAX_LENGTH,
    Channel,
    Delivery,
    DeliveryResult,
    InvalidMessage,
    Message,
    ProviderThrottled,
)
from mi_conjunto.notifications.domain.send_rate import (
    MAX_WAIT,
    Postpone,
    SendRate,
    WaitFor,
    before_sending,
)

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)


def test_a_message_needs_a_subject_and_a_body() -> None:
    Message("Convocatoria", "Asamblea el sábado.")
    for subject, body in [("", "x"), ("   ", "x"), ("x", ""), ("x", " \n ")]:
        with pytest.raises(InvalidMessage):
            Message(subject, body)


def test_a_message_has_bounded_lengths() -> None:
    Message("s" * SUBJECT_MAX_LENGTH, "b" * BODY_MAX_LENGTH)
    with pytest.raises(InvalidMessage):
        Message("s" * (SUBJECT_MAX_LENGTH + 1), "b")
    with pytest.raises(InvalidMessage):
        Message("s", "b" * (BODY_MAX_LENGTH + 1))


@pytest.mark.parametrize(
    "separator",
    ["\n", "\r", "\r\n", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"],
)
def test_a_subject_is_one_line_so_no_header_can_be_injected(separator: str) -> None:
    with pytest.raises(InvalidMessage):
        Message(f"one{separator}two", "body")


@pytest.mark.parametrize("bad", ["\x00", "\x07", "\x1b", "\ud800", "\x85"])
def test_control_characters_and_lone_surrogates_are_rejected_before_any_sql(bad: str) -> None:
    with pytest.raises(InvalidMessage):
        Message(f"sub{bad}ject", "body")
    with pytest.raises(InvalidMessage):
        Message("subject", f"bo{bad}dy")


def test_a_body_keeps_its_line_breaks_and_tabs() -> None:
    Message("Convocatoria", "Orden del día:\n\t1. Quórum\r\n\t2. Presupuesto")


def test_a_delivery_expires_after_90_days() -> None:
    delivery = Delivery(uuid4(), uuid4(), uuid4(), Channel.EMAIL, DeliveryResult.SENT, NOW, uuid4())
    assert delivery.expires_at == NOW + timedelta(days=90)


def test_a_delivery_time_is_timezone_aware() -> None:
    with pytest.raises(ValueError, match="timezone"):
        Delivery(
            uuid4(),
            uuid4(),
            uuid4(),
            Channel.EMAIL,
            DeliveryResult.SENT,
            NOW.replace(tzinfo=None),
            uuid4(),
        )


def test_throttled_keeps_its_delay() -> None:
    assert ProviderThrottled(timedelta(seconds=3)).after == timedelta(seconds=3)


def test_slots_use_90_percent_of_the_providers_limit() -> None:
    assert SendRate(10).interval == timedelta(microseconds=111_111)  # 9 per second
    assert SendRate(1).interval == timedelta(microseconds=1_111_111)
    for limit in (1, 3, 7, 10, 50):
        # Any `limit + 1` consecutive slots span more than a second, with room for jitter.
        assert SendRate(limit).interval * limit >= timedelta(seconds=1, milliseconds=100)
    with pytest.raises(ValueError):
        SendRate(0)


def test_a_near_slot_is_waited_for_and_a_far_one_postponed() -> None:
    assert before_sending(NOW - timedelta(seconds=1), NOW) == WaitFor(timedelta(0))
    assert before_sending(NOW, NOW) == WaitFor(timedelta(0))
    assert before_sending(NOW + MAX_WAIT, NOW) == WaitFor(MAX_WAIT)
    later = MAX_WAIT + timedelta(microseconds=1)
    assert before_sending(NOW + later, NOW) == Postpone(later)
