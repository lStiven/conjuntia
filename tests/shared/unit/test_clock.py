"""The real clock answers in UTC; the manual one only moves forward when told."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from mi_conjunto.shared.api import ManualClock, SystemClock

START = datetime(2026, 1, 1, 12, tzinfo=UTC)


def test_system_clock_is_aware_and_in_utc() -> None:
    assert SystemClock().now().utcoffset() == timedelta(0)


def test_manual_clock_stays_put_until_advanced() -> None:
    clock = ManualClock(START)
    assert clock.now() == clock.now() == START


def test_manual_clock_simulates_months_at_once() -> None:
    clock = ManualClock(START)
    clock.advance(timedelta(days=90))
    assert clock.now() == START + timedelta(days=90)


def test_manual_clock_converts_its_start_to_utc() -> None:
    bogota = timezone(timedelta(hours=-5))
    clock = ManualClock(datetime(2026, 1, 1, 7, tzinfo=bogota))
    assert clock.now() == START
    assert clock.now().tzinfo == UTC


def test_manual_clock_rejects_a_naive_start() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        ManualClock(datetime(2026, 1, 1))  # noqa: DTZ001 - the naive datetime is the point


def test_manual_clock_does_not_go_backwards() -> None:
    with pytest.raises(ValueError, match="backwards"):
        ManualClock(START).advance(timedelta(seconds=-1))
