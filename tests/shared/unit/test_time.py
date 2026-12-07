"""A date typed by a person ends at the next midnight in Colombia, written in UTC."""

from datetime import UTC, date, datetime, timedelta

import pytest

from mi_conjunto.shared.api import LOCAL_ZONE, end_of_local_day, local_date, start_of_local_day


def test_a_day_starts_at_its_colombian_midnight_and_ends_where_the_next_starts() -> None:
    day = date(2026, 3, 1)
    assert start_of_local_day(day) == datetime(2026, 3, 1, 5, tzinfo=UTC)
    assert end_of_local_day(day) == start_of_local_day(date(2026, 3, 2))


def test_the_local_date_of_an_instant_is_the_colombian_one() -> None:
    # 03:00 UTC on 2 March is still 1 March in Bogotá.
    assert local_date(datetime(2026, 3, 2, 3, tzinfo=UTC)) == date(2026, 3, 1)
    assert local_date(datetime(2026, 3, 2, 5, tzinfo=UTC)) == date(2026, 3, 2)


def test_the_day_ends_at_the_next_colombian_midnight_in_utc() -> None:
    # Bogotá is UTC-5 all year: local midnight of 1 March is 05:00 UTC.
    assert end_of_local_day(date(2026, 2, 28)) == datetime(2026, 3, 1, 5, tzinfo=UTC)


def test_the_answer_is_in_utc() -> None:
    assert end_of_local_day(date(2026, 6, 15)).tzinfo is UTC


def test_the_last_local_instant_of_the_day_is_still_inside_it() -> None:
    day = date(2026, 12, 31)
    until = end_of_local_day(day)
    last_moment = datetime(2026, 12, 31, 23, 59, 59, 999999, tzinfo=LOCAL_ZONE)
    assert last_moment < until
    assert until.astimezone(LOCAL_ZONE) == datetime(2027, 1, 1, tzinfo=LOCAL_ZONE)


def test_the_last_representable_date_has_no_end_and_callers_must_bound_it() -> None:
    with pytest.raises(OverflowError):
        end_of_local_day(date.max)


def test_consecutive_days_are_exactly_24_hours_apart_all_year() -> None:
    # Colombia has no daylight saving; a leap day included.
    day = date(2028, 1, 1)
    while day.year == 2028:
        assert end_of_local_day(day + timedelta(days=1)) - end_of_local_day(day) == timedelta(
            hours=24
        )
        day += timedelta(days=1)
