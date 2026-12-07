"""Keyset pagination against PostgreSQL, over shared.job (a timestamp and a uuid as keys)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import Boolean, ColumnElement, literal_column, select
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.adapters.pagination import (
    PageRequest,
    decode_cursor,
    encode_cursor,
    paginate,
)
from mi_conjunto.shared.adapters.tables import JobRow
from mi_conjunto.shared.api import ManualClock

A = uuid4()
KEYS = (JobRow.run_after.expression, JobRow.id.expression)


def key_of(row: JobRow) -> tuple[object, ...]:
    return (row.run_after, row.id)


def page(
    session_factory: sessionmaker[Session], request: PageRequest
) -> tuple[list[UUID], str | None]:
    with session_factory() as session:
        set_community_context(session, A)
        rows, cursor = paginate(session, select(JobRow), KEYS, request, key_of)
    return [row.id for row in rows], cursor


def test_pages_follow_the_keys_and_end_without_a_cursor(
    session_factory: sessionmaker[Session], enqueue: Callable[..., UUID], clock: ManualClock
) -> None:
    # Two jobs share an instant, so the id must break the tie.
    times = [clock.now() + timedelta(minutes=m) for m in (3, 1, 1, 2, 0)]
    ids = [enqueue(A, run_after=when) for when in times]
    expected = [job_id for _, job_id in sorted(zip(times, ids, strict=True))]

    seen: list[UUID] = []
    request = PageRequest(limit=2)
    pages = 0
    while True:
        chunk, cursor = page(session_factory, request)
        seen += chunk
        pages += 1
        if cursor is None:
            break
        request = PageRequest(limit=2, after=decode_cursor(cursor))
    assert seen == expected
    assert pages == 3


def test_an_exact_last_page_has_no_next_cursor(
    session_factory: sessionmaker[Session], enqueue: Callable[..., UUID]
) -> None:
    enqueue(A)
    enqueue(A)
    chunk, cursor = page(session_factory, PageRequest(limit=2))
    assert (len(chunk), cursor) == (2, None)


@pytest.mark.parametrize(
    "after",
    [("2026-03-01T15:00:00+00:00",), ("not a date", str(uuid4())), ("2026-03-01", "not-a-uuid")],
    ids=["too-few-values", "bad-date", "bad-uuid"],
)
def test_a_cursor_that_does_not_fit_the_keys_answers_422(
    session_factory: sessionmaker[Session], after: tuple[str, ...]
) -> None:
    with pytest.raises(HTTPException) as caught:
        page(session_factory, PageRequest(limit=2, after=after))
    assert caught.value.status_code == 422


def test_a_cursor_never_reaches_another_communitys_rows(
    session_factory: sessionmaker[Session], enqueue: Callable[..., UUID], clock: ManualClock
) -> None:
    enqueue(uuid4())  # another community's job
    start = encode_cursor([clock.now() - timedelta(days=1), UUID(int=0)])
    chunk, cursor = page(session_factory, PageRequest(limit=10, after=decode_cursor(start)))
    assert (chunk, cursor) == ([], None)


@pytest.mark.parametrize(
    "key", [literal_column("true", Boolean), literal_column("1")], ids=["boolean", "untyped"]
)
def test_a_key_without_a_cursor_parser_fails_on_the_first_page(
    session_factory: sessionmaker[Session], key: ColumnElement[object]
) -> None:
    with session_factory() as session, pytest.raises(TypeError, match="no cursor parser"):
        paginate(session, select(JobRow), [key, JobRow.id.expression], PageRequest(limit=2), key_of)
