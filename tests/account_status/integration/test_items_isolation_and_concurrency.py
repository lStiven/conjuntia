"""Tenant isolation of outstanding items, what the application role may not do to them, and (C)
two administrators closing one item at the same time (account_status `CLAUDE.md`)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import timedelta
from threading import Barrier, BrokenBarrierError, Event
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker
from tests.residents.integration.support import NOW, new_community, new_unit

from mi_conjunto.account_status.adapters.postgres_repositories import (
    CommunityUnits,
    PostgresItemRepository,
)
from mi_conjunto.account_status.application.items_csv import ItemsCsv
from mi_conjunto.account_status.domain.item import ItemId, ItemKind, OutstandingItem
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

WHO = UUID(int=7)
RELEASE_AFTER = 1.0  # seconds the first closing holds its transaction open


def an_item(community: CommunityId, unit: UnitId) -> OutstandingItem:
    return OutstandingItem.open(
        id=ItemId(uuid4()),
        community_id=community,
        unit_id=unit,
        kind=ItemKind.OTHER,
        reason="Pending",
        incurred_on=NOW.date(),
        now=NOW,
        by=WHO,
    )


def stored(
    session_factory: sessionmaker[Session], community: CommunityId, unit: UnitId
) -> OutstandingItem:
    item = an_item(community, unit)
    with session_factory.begin() as session:
        set_community_context(session, community)
        PostgresItemRepository(session).add(item)
    return item


def test_one_community_never_sees_or_writes_the_items_of_another(
    session_factory: sessionmaker[Session],
) -> None:
    mine = new_community(session_factory)
    other = new_community(session_factory, "800197268-4")
    unit = new_unit(session_factory, mine)
    item = stored(session_factory, mine, unit)

    with session_factory.begin() as session:
        set_community_context(session, other)
        repository = PostgresItemRepository(session)
        assert repository.get(other, item.id) is None
        assert repository.get(mine, item.id) is None  # the context wins over a wrong filter
        assert repository.of_unit(mine, unit) == []
        assert repository.close(mine, item.id, NOW, WHO) is None
    with session_factory.begin() as session:  # no context at all
        count = session.execute(text("SELECT count(*) FROM account_status.outstanding_item"))
        assert count.scalar_one() == 0
    with session_factory.begin() as session:
        set_community_context(session, other)
        with pytest.raises(DBAPIError):  # a row for the other community is refused
            PostgresItemRepository(session).add(an_item(mine, unit))


def test_an_item_can_only_be_closed_never_rewritten_or_deleted(
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    item = stored(session_factory, community, unit)
    params = {"id": item.id}

    for statement in (
        "DELETE FROM account_status.outstanding_item WHERE id = :id",
        "UPDATE account_status.outstanding_item SET reason = 'edited' WHERE id = :id",
        "UPDATE account_status.outstanding_item SET valid_from = now() WHERE id = :id",
    ):
        with session_factory() as session:
            set_community_context(session, community)
            with pytest.raises(ProgrammingError):
                session.execute(text(statement), params)


def test_two_administrators_closing_one_item_at_once_have_one_winner(
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    item = stored(session_factory, community, unit)
    first_updated = Event()
    outcomes: dict[str, OutstandingItem | None] = {}

    def first() -> None:
        # Holds its transaction open after the update, so the second closes while it is
        # pending: a read-then-write close would let both through.
        with session_factory.begin() as session:
            set_community_context(session, community)
            outcomes["first"] = PostgresItemRepository(session).close(
                community, item.id, NOW + timedelta(days=1), WHO
            )
            first_updated.set()
            Event().wait(RELEASE_AFTER)

    def second() -> None:
        assert first_updated.wait(5)
        with session_factory.begin() as session:
            set_community_context(session, community)
            outcomes["second"] = PostgresItemRepository(session).close(
                community, item.id, NOW + timedelta(days=2), UUID(int=8)
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        for future in [pool.submit(first), pool.submit(second)]:
            future.result(timeout=15)

    assert outcomes["first"] is not None
    assert outcomes["second"] is None
    with session_factory.begin() as session:
        set_community_context(session, community)
        final = PostgresItemRepository(session).get(community, item.id)
    assert final is not None
    assert final.valid_until == NOW + timedelta(days=1)
    assert final.closed_by == WHO


def test_two_closing_files_listing_the_same_units_in_opposite_orders_never_deadlock(
    session_factory: sessionmaker[Session],
) -> None:
    """(C) Each file closes the units one statement at a time, so a fixed order is what lets two
    files queue instead of waiting on each other. Each thread waits, after its first statement,
    for the other's first one: without the order they hold one unit each and deadlock."""

    community = new_community(session_factory)
    first, second = (
        new_unit(session_factory, community),
        new_unit(session_factory, community, "102"),
    )
    stored(session_factory, community, first)
    stored(session_factory, community, second)
    meeting = Barrier(2)

    class Slow(PostgresItemRepository):
        calls = 0

        def close_open(self, *args: object, **kwargs: object) -> int:
            done = super().close_open(*args, **kwargs)  # type: ignore[arg-type]
            self.calls += 1
            if self.calls == 1:
                # A broken barrier means the other file is queued behind this one's lock: ordered.
                with suppress(BrokenBarrierError):
                    meeting.wait(timeout=2)
            return done

    def close(lines: list[str]) -> int:
        with session_factory.begin() as session:
            set_community_context(session, community)
            report = ItemsCsv(
                Slow(session), CommunityUnits(session), ManualClock(NOW + timedelta(days=1))
            ).close_items(community, lines, by=WHO, by_platform=False)
            return report.items_closed

    header = "tower,number,kind"
    with ThreadPoolExecutor(max_workers=2) as pool:
        ab = pool.submit(close, [header, "A,101,", "A,102,"])
        ba = pool.submit(close, [header, "A,102,", "A,101,"])
        closed = ab.result(timeout=20) + ba.result(timeout=20)

    assert closed == 2  # every item is closed exactly once, by whichever file got there first
