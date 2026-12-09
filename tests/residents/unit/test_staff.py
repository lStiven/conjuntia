"""The hourly cap of staff registrations per community (`domain/staff.py`)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import uuid4

import pytest

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.application.people import People
from mi_conjunto.residents.application.ports import ChangeLog
from mi_conjunto.residents.application.staff import RegisterStaff
from mi_conjunto.residents.domain.person import DocumentType
from mi_conjunto.residents.domain.staff import (
    STAFF_PER_HOUR,
    STAFF_WINDOW,
    StaffLimitReached,
    staff_wait,
)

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


class _NoPeople(People):
    """The cap refuses before anyone is registered, so nothing here is ever called."""

    def __init__(self) -> None:
        pass


class _SlowLock:
    """A change log whose lock takes ten minutes to be granted, as a busy community does."""

    def __init__(self, clock: _Clock, recent: list[datetime]) -> None:
        self._clock = clock
        self._recent = recent

    def lock_staff(self, community_id: CommunityId) -> None:
        self._clock.current += timedelta(minutes=10)

    def staff_registered_since(self, community_id: CommunityId, since: datetime) -> list[datetime]:
        return self._recent


class _Clock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def now(self) -> datetime:
        return self.current


def test_the_cap_is_counted_with_the_time_after_the_lock_is_granted() -> None:
    clock = _Clock(NOW)
    log = _SlowLock(clock, minutes_ago(*range(20)))
    register = RegisterStaff(_NoPeople(), cast(ChangeLog, log), clock)

    with pytest.raises(StaffLimitReached) as refused:
        register(
            CommunityId(uuid4()),
            uuid4(),
            full_name="Ana",
            document_type=DocumentType.CC,
            document_number="123456",
            email="ana@example.com",
        )

    # 41 minutes counted at the first instant; ten minutes passed waiting for the lock.
    assert refused.value.wait == timedelta(minutes=31)
