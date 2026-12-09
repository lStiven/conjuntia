"""The hourly cap of staff registrations per community (`domain/staff.py`)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from mi_conjunto.residents.domain.staff import STAFF_PER_HOUR, STAFF_WINDOW, staff_wait

NOW = datetime(2026, 12, 9, 15, tzinfo=UTC)


def minutes_ago(*minutes: float) -> list[datetime]:
    return [NOW - timedelta(minutes=m) for m in minutes]


def test_the_cap_is_twenty_within_one_hour() -> None:
    assert (20, timedelta(hours=1)) == (STAFF_PER_HOUR, STAFF_WINDOW)


def test_nineteen_in_the_window_leave_room_for_one_more() -> None:
    assert staff_wait(minutes_ago(*range(19)), NOW) is None


def test_twenty_in_the_window_wait_until_the_oldest_turns_one_hour_old() -> None:
    recent = minutes_ago(*range(20))  # the oldest is 19 minutes old

    assert staff_wait(recent, NOW) == timedelta(minutes=41)


def test_the_order_given_does_not_matter() -> None:
    recent = minutes_ago(*reversed(range(20)))

    assert staff_wait(recent, NOW) == timedelta(minutes=41)


def test_with_more_than_twenty_the_wait_frees_down_to_nineteen() -> None:
    # 22 inside: three must leave before one fits, so the third oldest decides.
    recent = minutes_ago(*range(22))

    assert staff_wait(recent, NOW) == timedelta(minutes=60 - 19)


def test_a_registration_exactly_one_hour_old_is_outside_the_window() -> None:
    recent = [*minutes_ago(*range(19)), NOW - STAFF_WINDOW]

    assert staff_wait(recent, NOW) is None


def test_one_a_moment_younger_than_an_hour_still_counts() -> None:
    almost = NOW - STAFF_WINDOW + timedelta(microseconds=1)
    recent = [*minutes_ago(*range(19)), almost]

    assert staff_wait(recent, NOW) == timedelta(microseconds=1)
