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
)
from mi_conjunto.notifications.domain.send_rate import (
    SendRate,
)

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)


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


def test_slots_use_90_percent_of_the_providers_limit() -> None:
    assert SendRate(10).interval == timedelta(microseconds=111_111)  # 9 per second
    assert SendRate(1).interval == timedelta(microseconds=1_111_111)
    for limit in (1, 3, 7, 10, 50):
        # Any `limit + 1` consecutive slots span more than a second, with room for jitter.
        assert SendRate(limit).interval * limit >= timedelta(seconds=1, milliseconds=100)
    with pytest.raises(ValueError):
        SendRate(0)
