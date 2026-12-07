"""communities.unit under row-level security, run as the application role (M4.4)."""

from __future__ import annotations

from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import CursorResult, delete, func, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_repository import PostgresCommunityRepository
from mi_conjunto.communities.adapters.postgres_unit_repository import PostgresUnitRepository
from mi_conjunto.communities.adapters.tables import UnitRow
from mi_conjunto.communities.domain.community import Community, CommunityId
from mi_conjunto.communities.domain.nit import Nit
from mi_conjunto.communities.domain.unit import Unit, UnitId
from mi_conjunto.shared.adapters.community_context import set_community_context

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)


@contextmanager
def rls_violation() -> Generator[None]:
    """Expect a row-level security rejection (SQLSTATE 42501), not just any database error."""
    with pytest.raises(DBAPIError) as raised:
        yield
    assert getattr(raised.value.orig, "sqlstate", None) == "42501"


def new_community(session_factory: sessionmaker[Session], nit: str) -> CommunityId:
    community = Community.register(
        id=CommunityId(uuid4()),
        name="Torres",
        nit=Nit.parse(nit),
        city="Bogotá",
        address="Calle 1",
        now=NOW,
    )
    with session_factory.begin() as session:
        assert PostgresCommunityRepository(session).add(community)
    return community.id


def unit(community_id: CommunityId, tower: str = "A", number: str = "101") -> Unit:
    return Unit(
        id=UnitId(uuid4()),
        community_id=community_id,
        tower=tower,
        number=number,
        coefficient=Decimal("1.5"),
        created_at=NOW,
    )


def insert_as(session_factory: sessionmaker[Session], context: UUID, value: Unit) -> bool:
    with session_factory.begin() as session:
        set_community_context(session, context)
        return PostgresUnitRepository(session).add(value)


@pytest.fixture
def two(session_factory: sessionmaker[Session]) -> tuple[CommunityId, CommunityId]:
    a = new_community(session_factory, "900123456-8")
    b = new_community(session_factory, "800197268-4")
    return a, b


def test_saved_unit_comes_back_equal_and_listed(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, _ = two
    original = unit(a)
    assert insert_as(session_factory, a, original)
    with session_factory() as session:
        set_community_context(session, a)
        repo = PostgresUnitRepository(session)
        assert repo.get(a, original.id) == original
        assert repo.list(a) == [original]


def test_unfiltered_queries_as_a_never_return_b(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, b = two
    insert_as(session_factory, a, unit(a))
    insert_as(session_factory, b, unit(b))
    with session_factory() as session:
        set_community_context(session, a)
        raw = session.execute(text("SELECT community_id FROM communities.unit")).scalars().all()
        core = session.execute(select(UnitRow.community_id)).scalars().all()
        assert raw == [a]
        assert core == [a]


def test_without_context_nothing_is_read_or_written(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, _ = two
    insert_as(session_factory, a, unit(a))
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(UnitRow)) == 0
        assert PostgresUnitRepository(session).list(a) == []
        with rls_violation():
            PostgresUnitRepository(session).add(unit(a, number="102"))


def test_insert_with_another_community_is_rejected(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, b = two
    with rls_violation():
        insert_as(session_factory, a, unit(b))


def test_update_cannot_move_a_unit_and_cannot_touch_a_foreign_one(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, b = two
    insert_as(session_factory, a, unit(a))
    foreign = unit(b)
    insert_as(session_factory, b, foreign)
    with session_factory() as session:
        set_community_context(session, a)
        touched = session.execute(update(UnitRow).where(UnitRow.id == foreign.id).values(tower="Z"))
        assert isinstance(touched, CursorResult)
        assert touched.rowcount == 0
        with rls_violation():
            session.execute(update(UnitRow).values(community_id=b))


def test_repository_hides_a_foreign_unit_even_by_id(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, b = two
    foreign = unit(b)
    insert_as(session_factory, b, foreign)
    with session_factory() as session:
        set_community_context(session, a)
        repo = PostgresUnitRepository(session)
        assert repo.get(a, foreign.id) is None
        assert repo.get(b, foreign.id) is None  # RLS stops even a wrong explicit filter
    with session_factory() as session:
        # Second layer alone: context B, but asking as A still finds nothing.
        set_community_context(session, b)
        assert PostgresUnitRepository(session).get(a, foreign.id) is None
        assert PostgresUnitRepository(session).list(a) == []


def test_duplicate_in_one_community_conflicts_but_not_across_communities(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, b = two
    assert insert_as(session_factory, a, unit(a))
    assert not insert_as(session_factory, a, unit(a))
    assert insert_as(session_factory, b, unit(b))


def test_a_unit_is_never_deleted(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    """Other modules keep unit ids without a foreign key (residents), so PostgreSQL holds
    that a unit never disappears: the application role has no DELETE on it."""
    a, _ = two
    kept = unit(a)
    insert_as(session_factory, a, kept)
    with session_factory() as session:
        set_community_context(session, a)
        with pytest.raises(DBAPIError) as raised:
            session.execute(delete(UnitRow))
        assert getattr(raised.value.orig, "sqlstate", None) == "42501"  # insufficient_privilege
    with session_factory() as session:
        set_community_context(session, a)
        assert PostgresUnitRepository(session).list(a) == [kept]


def test_returning_in_a_never_yields_rows_of_b(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, b = two
    own = unit(a)
    insert_as(session_factory, a, own)
    foreign = unit(b)
    insert_as(session_factory, b, foreign)
    with session_factory.begin() as session:
        set_community_context(session, a)
        updated = session.execute(
            update(UnitRow).values(tower="Z").returning(UnitRow.id, UnitRow.community_id)
        ).all()
        assert [(row.id, row.community_id) for row in updated] == [(own.id, a)]
    with session_factory() as session:
        set_community_context(session, b)
        assert PostgresUnitRepository(session).get(b, foreign.id) == foreign


def test_on_conflict_do_nothing_cannot_probe_a_foreign_key_for_existence(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, b = two
    existing = unit(b)
    insert_as(session_factory, b, existing)
    # Same (community, tower, number) as the foreign row: must raise, not return False.
    with rls_violation():
        insert_as(session_factory, a, unit(b, existing.tower, existing.number))
    # Own duplicate stays the quiet False the repository promises.
    own = unit(a)
    assert insert_as(session_factory, a, own)
    assert not insert_as(session_factory, a, unit(a, own.tower, own.number))


def test_database_rejects_bad_values(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, _ = two
    for tower, number, coefficient in (
        (" A", "1", 1),
        ("A", "", 1),
        ("A", "1", 0),
        ("A", "1", 101),
    ):
        with session_factory() as session, pytest.raises(IntegrityError):
            set_community_context(session, a)
            session.execute(
                text("INSERT INTO communities.unit VALUES (:id, :c, :t, :n, :k, now())"),
                {"id": uuid4(), "c": a, "t": tower, "n": number, "k": coefficient},
            )


def test_composite_key_exists_for_future_foreign_keys(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, _ = two
    with session_factory() as session:
        set_community_context(session, a)
        names = session.execute(
            text(
                "SELECT conname FROM pg_constraint "
                "WHERE conrelid = 'communities.unit'::regclass AND contype = 'u'"
            )
        ).scalars()
        assert set(names) == {"uq_unit_community_tower_number", "uq_unit_community_id_id"}


def test_simultaneous_inserts_of_the_same_unit_one_wins(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, _ = two
    contenders = 5
    start = Barrier(contenders, timeout=10)

    def add(_: int) -> bool:
        with session_factory.begin() as session:
            set_community_context(session, a)
            repo = PostgresUnitRepository(session)
            candidate = unit(a)
            start.wait()
            return repo.add(candidate)

    with ThreadPoolExecutor(max_workers=contenders) as pool:
        results = list(pool.map(add, range(contenders)))

    assert sorted(results) == [False] * (contenders - 1) + [True]
    with session_factory() as session:
        set_community_context(session, a)
        assert len(PostgresUnitRepository(session).list(a)) == 1
