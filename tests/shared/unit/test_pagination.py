"""The cursor is opaque, round-trips its values and rejects anything this API did not make."""

from __future__ import annotations

import base64
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException

from mi_conjunto.shared.adapters.pagination import (
    DEFAULT_LIMIT,
    PageRequest,
    _decimal,
    _int,
    decode_cursor,
    encode_cursor,
    page_request,
)


def test_a_cursor_round_trips_its_values_as_text() -> None:
    key = uuid4()
    when = datetime(2026, 3, 1, 15, tzinfo=UTC)
    cursor = encode_cursor([when, 7, key])
    assert "=" not in cursor
    assert decode_cursor(cursor) == (str(when), "7", str(key))


@pytest.mark.parametrize(
    "cursor",
    [
        "%%%",
        base64.urlsafe_b64encode(b"not json").decode(),
        base64.urlsafe_b64encode(b'{"a": 1}').decode(),
        base64.urlsafe_b64encode(b"[]").decode(),
        base64.urlsafe_b64encode(b"[1, 2]").decode(),
        base64.urlsafe_b64encode(b"\xff\xfe").decode(),
        base64.urlsafe_b64encode(b'["a\\u0000b"]').decode(),
        base64.urlsafe_b64encode(b'["\\udc80"]').decode(),
    ],
    ids=[
        "not-base64",
        "not-json",
        "not-a-list",
        "empty",
        "not-text",
        "not-utf8",
        "nul",
        "surrogate",
    ],
)
def test_a_foreign_cursor_is_rejected(cursor: str) -> None:
    with pytest.raises(ValueError, match="Invalid cursor"):
        decode_cursor(cursor)


def test_the_first_page_has_no_cursor() -> None:
    assert page_request() == PageRequest(DEFAULT_LIMIT)


def test_a_page_request_carries_the_decoded_cursor() -> None:
    assert page_request(10, encode_cursor(["a", "b"])) == PageRequest(10, ("a", "b"))


def test_an_invalid_cursor_answers_422() -> None:
    with pytest.raises(HTTPException) as caught:
        page_request(10, "%%%")
    assert (caught.value.status_code, caught.value.detail) == (422, "Invalid cursor")


@pytest.mark.parametrize("text", ["NaN", "sNaN", "Infinity", "1E+999999", "-1E-999999"])
def test_a_decimal_key_must_be_finite_and_of_sane_size(text: str) -> None:
    with pytest.raises(ValueError):
        _decimal(text)


@pytest.mark.parametrize("text", [str(2**63), str(-(2**63) - 1)])
def test_an_integer_key_must_fit_a_bigint(text: str) -> None:
    with pytest.raises(ValueError):
        _int(text)


def test_keys_in_range_are_read_back() -> None:
    assert (_int(str(2**63 - 1)), _decimal("12.500")) == (2**63 - 1, Decimal("12.500"))
