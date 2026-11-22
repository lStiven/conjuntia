"""Retry rules of the queue (approved 2026-11-22): 5 attempts, capped exponential backoff."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from mi_conjunto.shared.domain.jobs import (
    ERROR_MAX_LENGTH,
    MAX_ATTEMPTS,
    FailForGood,
    PermanentJobError,
    RetryAt,
    RetryJobLater,
    after_failure,
    describe,
    retry_delay,
)

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)


@pytest.mark.parametrize(
    ("attempt", "minutes"), [(1, 1), (2, 2), (3, 4), (4, 8), (5, 16), (6, 30), (40, 30)]
)
def test_the_delay_doubles_from_one_minute_up_to_thirty(attempt: int, minutes: int) -> None:
    assert retry_delay(attempt, jitter=0) == timedelta(minutes=minutes)


@pytest.mark.parametrize(("jitter", "seconds"), [(-1, 48), (1, 72), (0.5, 66)])
def test_the_jitter_moves_the_delay_up_to_twenty_percent(jitter: float, seconds: int) -> None:
    assert retry_delay(1, jitter) == timedelta(seconds=seconds)


@pytest.mark.parametrize(("attempt", "jitter"), [(0, 0), (1, 1.01), (1, -1.01)])
def test_the_delay_rejects_impossible_inputs(attempt: int, jitter: float) -> None:
    with pytest.raises(ValueError):
        retry_delay(attempt, jitter)


def test_a_transient_error_is_retried_after_the_backoff() -> None:
    outcome = after_failure(2, TimeoutError("slow"), now=NOW, jitter=0)
    assert outcome == RetryAt(NOW + timedelta(minutes=2), "TimeoutError")


@pytest.mark.parametrize(
    ("after", "wait"),
    [
        (timedelta(minutes=7), timedelta(minutes=7)),  # respected
        (timedelta(0), timedelta(minutes=2)),  # never sooner than the formula
        (timedelta(days=3650), timedelta(minutes=30)),  # never later than the cap
        (timedelta.max, timedelta(minutes=30)),  # no overflow either
    ],
    ids=["respected", "floor", "cap", "huge"],
)
def test_the_providers_retry_after_is_kept_between_the_formula_and_the_cap(
    after: timedelta, wait: timedelta
) -> None:
    outcome = after_failure(2, RetryJobLater(after), now=NOW, jitter=0)
    assert isinstance(outcome, RetryAt)
    assert outcome.when == NOW + wait


def test_a_permanent_error_fails_at_once_even_on_the_first_attempt() -> None:
    outcome = after_failure(1, PermanentJobError("invalid address"), now=NOW, jitter=0)
    assert outcome == FailForGood("PermanentJobError: invalid address")


@pytest.mark.parametrize(
    "error", [TimeoutError(), RetryJobLater(timedelta(seconds=5))], ids=["transient", "later"]
)
def test_the_fifth_failed_attempt_fails_the_job(error: Exception) -> None:
    assert isinstance(after_failure(MAX_ATTEMPTS, error, now=NOW, jitter=0), FailForGood)
    assert isinstance(after_failure(MAX_ATTEMPTS - 1, error, now=NOW, jitter=0), RetryAt)


def test_a_retry_cannot_be_in_the_past() -> None:
    with pytest.raises(ValueError):
        RetryJobLater(timedelta(seconds=-1))


def test_other_errors_keep_only_their_type_so_no_data_is_stored() -> None:
    assert describe(ValueError("ana@example.com was rejected")) == "ValueError"


def test_the_stored_error_is_truncated() -> None:
    text = describe(PermanentJobError("x" * 2 * ERROR_MAX_LENGTH))
    assert len(text) == ERROR_MAX_LENGTH
