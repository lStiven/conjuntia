"""Keyset (cursor) pagination for list endpoints.

A route declares `page: Pagination` (`?limit=&cursor=`) and answers a `CursorPage[Item]`
built with `paginate`. Rows are ordered by `keys` ascending; the last key must make the
order unique (normally the id) and no key may be NULL. The cursor is opaque to the client: the
sort-key values of the last row returned, base64url-encoded. It is not signed and needs no
secret: it only says where to resume, and every query is still filtered by the session's
community and the route's own conditions, so a forged cursor reveals nothing new. A cursor
that cannot be decoded answers 422.

Unlike limit/offset, pages stay stable when rows are inserted meanwhile and the cost does
not grow with the page number; there is no total count and no jumping to page N.
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Final
from uuid import UUID

from fastapi import Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import ColumnElement, Select, tuple_
from sqlalchemy.orm import Session

DEFAULT_LIMIT: Final = 50
MAX_LIMIT: Final = 100
CURSOR_MAX_LENGTH: Final = 512
INVALID_CURSOR: Final = "Invalid cursor"

BIGINT_MAX: Final = 2**63 - 1
DECIMAL_MAX_EXPONENT: Final = 1000


def _int(text: str) -> int:
    value = int(text)
    if not -BIGINT_MAX - 1 <= value <= BIGINT_MAX:
        raise ValueError(INVALID_CURSOR)
    return value


def _decimal(text: str) -> Decimal:
    value = Decimal(text)
    if not value.is_finite() or abs(value.adjusted()) > DECIMAL_MAX_EXPONENT:
        raise ValueError(INVALID_CURSOR)
    return value


_PARSERS: Final[dict[type, Callable[[str], object]]] = {
    str: str,
    int: _int,
    Decimal: _decimal,
    UUID: UUID,
    datetime: datetime.fromisoformat,
    date: date.fromisoformat,
}


def _parsers(keys: Sequence[ColumnElement[object]]) -> list[Callable[[str], object]]:
    """How to read each key back from a cursor. Checked on every page, the first one included,
    so a key of an unsupported type fails in the first test instead of on a real page 2."""
    parsers = []
    for key in keys:
        try:
            python_type = key.type.python_type
        except NotImplementedError:
            python_type = None
        parser = _PARSERS.get(python_type) if python_type else None
        if parser is None:
            raise TypeError(f"Cannot paginate by {key}: its type has no cursor parser.")
        parsers.append(parser)
    return parsers


class CursorPage[T](BaseModel):
    items: list[T]
    next_cursor: str | None


@dataclass(frozen=True, slots=True)
class PageRequest:
    limit: int
    after: tuple[str, ...] | None = None


def encode_cursor(values: Sequence[object]) -> str:
    raw = json.dumps([str(value) for value in values], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[str, ...]:
    """The cursor's values as text; `ValueError` if it is not one this API produced."""
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        values = json.loads(raw)
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(INVALID_CURSOR) from error
    if not isinstance(values, list) or not values or not all(isinstance(v, str) for v in values):
        raise ValueError(INVALID_CURSOR)
    for value in values:
        # PostgreSQL text holds no NUL, and a lone surrogate cannot be encoded to send it.
        if "\x00" in value:
            raise ValueError(INVALID_CURSOR)
        try:
            value.encode()
        except UnicodeEncodeError:
            raise ValueError(INVALID_CURSOR) from None
    return tuple(values)


def _invalid_cursor() -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=INVALID_CURSOR)


def page_request(
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(min_length=1, max_length=CURSOR_MAX_LENGTH)] = None,
) -> PageRequest:
    if cursor is None:
        return PageRequest(limit)
    try:
        return PageRequest(limit, decode_cursor(cursor))
    except ValueError:
        raise _invalid_cursor() from None


Pagination = Annotated[PageRequest, Depends(page_request)]


def paginate[R](
    session: Session,
    statement: Select[R],
    keys: Sequence[ColumnElement[object]],
    page: PageRequest,
    key_of: Callable[[R], Sequence[object]],
) -> tuple[list[R], str | None]:
    """One page of `statement` (a single-entity select) and the cursor of the next page."""
    parsers = _parsers(keys)
    if page.after is not None:
        if len(page.after) != len(keys):
            raise _invalid_cursor()
        try:
            after = [parse(value) for parse, value in zip(parsers, page.after, strict=True)]
        except (ValueError, InvalidOperation):
            raise _invalid_cursor() from None
        statement = statement.where(tuple_(*keys) > tuple_(*after))
    rows = list(session.scalars(statement.order_by(*keys).limit(page.limit + 1)))
    if len(rows) <= page.limit:
        return rows, None
    rows = rows[: page.limit]
    return rows, encode_cursor(key_of(rows[-1]))
