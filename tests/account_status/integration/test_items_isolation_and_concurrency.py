"""Tenant isolation of outstanding items, what the application role may not do to them, and (C)
two administrators closing one item at the same time (account_status `CLAUDE.md`)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import timedelta
from threading import Barrier, BrokenBarrierError, Event, Timer
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker
from tests.residents.integration.support import NOW, new_community, new_unit

from mi_conjunto.account_status.adapters.postgres_repositories import (
    RETENTION,
    CommunityUnits,
    PostgresItemRepository,
    PostgresUploadRepository,
)
from mi_conjunto.account_status.application.items_csv import ItemsCsv
from mi_conjunto.account_status.application.ports import UploadInProgress
from mi_conjunto.account_status.application.uploads import IdempotentUploads
from mi_conjunto.account_status.domain.item import ItemId, ItemKind, OutstandingItem
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

WHO = UUID(int=7)
SHA = "a" * 64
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


def test_two_requests_with_one_key_at_once_apply_the_file_once(
    session_factory: sessionmaker[Session],
) -> None:
    """(C) Both requests run the real order (wait for the key, replay or apply, remember). The
    first holds its transaction open after applying the file, so without the lock the second
    would decide the key is new and apply the file again."""
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    applied = Event()
    release = Event()
    outcomes: dict[str, tuple[dict[str, object], bool]] = {}
    rows = [
        "tower,number,kind,reason,incurred_on",
        "A,101,fine,Noise,",
    ]

    def request(name: str, wait: bool) -> None:
        with session_factory.begin() as session:
            set_community_context(session, community)
            csv = ItemsCsv(
                PostgresItemRepository(session), CommunityUnits(session), ManualClock(NOW)
            )

            def apply() -> dict[str, object]:
                done = csv.apply_open(community, csv.read_open(rows), by=WHO, by_platform=False)
                if wait:
                    applied.set()
                    assert release.wait(5)
                return {"items_opened": done.items_opened}

            outcomes[name] = IdempotentUploads(
                PostgresUploadRepository(session), ManualClock(NOW)
            ).run(community, "key", "open", SHA, apply, by=WHO, by_platform=False)

    def first() -> None:
        request("first", wait=True)

    def second() -> None:
        assert applied.wait(5)
        Timer(RELEASE_AFTER, release.set).start()
        request("second", wait=False)

    with ThreadPoolExecutor(max_workers=2) as pool:
        for future in [pool.submit(first), pool.submit(second)]:
            future.result(timeout=15)

    assert outcomes["first"] == ({"items_opened": 1}, False)
    assert outcomes["second"] == ({"items_opened": 1}, True)  # replayed, not applied again
    with session_factory.begin() as session:
        set_community_context(session, community)
        assert len(PostgresItemRepository(session).of_unit(community, unit)) == 1


def test_a_key_held_by_a_slow_request_makes_the_next_one_give_up_and_restores_the_timeout(
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)
    held = Event()
    release = Event()

    def holder() -> None:
        with session_factory.begin() as session:
            set_community_context(session, community)
            PostgresUploadRepository(session).lock(community, "key")
            held.set()
            assert release.wait(5)

    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(holder)
        assert held.wait(5)
        with session_factory.begin() as session:
            set_community_context(session, community)
            repository = PostgresUploadRepository(session, lock_timeout_ms=200)
            before = session.execute(text("SELECT current_setting('lock_timeout')")).scalar_one()
            with pytest.raises(UploadInProgress):
                repository.lock(community, "key")
        release.set()
        running.result(timeout=10)

    with session_factory.begin() as session:  # free again, and the setting comes back
        set_community_context(session, community)
        repository = PostgresUploadRepository(session, lock_timeout_ms=200)
        repository.lock(community, "key")
        after = session.execute(text("SELECT current_setting('lock_timeout')")).scalar_one()
    assert after == before


def test_a_new_upload_clears_only_its_own_communitys_keys_older_than_the_retention(
    session_factory: sessionmaker[Session],
) -> None:
    """Keys are kept for at least 30 days; each new upload of a community clears that community's
    older ones, so the table is bounded without a job (author delegated, 2026-12-08)."""
    mine, theirs = new_community(session_factory), new_community(session_factory, "800197268-4")
    clock = ManualClock(NOW)

    def remember(community: CommunityId, key: str) -> None:
        with session_factory.begin() as session:
            set_community_context(session, community)
            IdempotentUploads(PostgresUploadRepository(session), clock).remember(
                community, key, "open", SHA, {"items_opened": 1}, by=WHO, by_platform=False
            )

    def keys(community: CommunityId) -> set[str]:
        with session_factory() as session:
            set_community_context(session, community)
            return set(session.scalars(text("SELECT key FROM account_status.csv_upload")))

    remember(mine, "old")
    remember(theirs, "theirs-old")
    clock.advance(RETENTION - timedelta(days=1))
    remember(mine, "recent")  # 29 days later: "old" is still remembered
    assert keys(mine) == {"old", "recent"}

    clock.advance(timedelta(days=2))  # 31 days after "old", 2 after "recent"
    remember(mine, "newest")

    assert keys(mine) == {"recent", "newest"}  # "old" is gone, the recent ones stay
    assert keys(theirs) == {"theirs-old"}  # another community's keys are not touched


def test_a_bare_delete_of_the_keys_reaches_only_the_callers_community(
    session_factory: sessionmaker[Session],
) -> None:
    """The application role may delete keys (retention), but row-level security alone, not the
    repository's filter, confines a `DELETE` to its community; without a context it deletes
    nothing."""
    mine, theirs = new_community(session_factory), new_community(session_factory, "800197268-4")
    for community in (mine, theirs):
        with session_factory.begin() as session:
            set_community_context(session, community)
            IdempotentUploads(PostgresUploadRepository(session), ManualClock(NOW)).remember(
                community, "k", "open", SHA, {"items_opened": 1}, by=WHO, by_platform=False
            )

    delete_all = text("DELETE FROM account_status.csv_upload RETURNING id")
    with session_factory.begin() as session:  # no community context
        assert session.execute(delete_all).all() == []
    with session_factory.begin() as session:
        set_community_context(session, mine)
        assert len(session.execute(delete_all).all()) == 1
    with session_factory() as session:
        set_community_context(session, theirs)
        assert session.execute(text("SELECT count(*) FROM account_status.csv_upload")).scalar() == 1


def test_an_applied_file_is_remembered_once_and_never_rewritten(
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)
    with session_factory.begin() as session:
        set_community_context(session, community)
        uploads = IdempotentUploads(PostgresUploadRepository(session), ManualClock(NOW))
        uploads.remember(
            community, "k", "close", SHA, {"items_closed": 0}, by=WHO, by_platform=True
        )

    with session_factory() as session:  # rewriting is refused; clearing is the retention's job
        set_community_context(session, community)
        with pytest.raises(ProgrammingError):
            session.execute(text("UPDATE account_status.csv_upload SET response = '{}'::jsonb"))
    with session_factory.begin() as session:  # another community sees nothing
        set_community_context(session, new_community(session_factory, "800197268-4"))
        assert PostgresUploadRepository(session).find(community, "k") is None
