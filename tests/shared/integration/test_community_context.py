"""Community context and row-level security, run as the application role (M4.2).

The probe table is created by the owner role with the policy the approved design
prescribes for every table with `community_id`; business migrations are untouched.
"""

from __future__ import annotations

from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import CursorResult, Engine, create_engine, event, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.database import make_session_factory
from mi_conjunto.settings import DatabaseSettings
from mi_conjunto.shared.adapters.community_context import (
    INFO_KEY,
    clear_account_context,
    set_account_context,
)
from mi_conjunto.shared.api import CommunityContext, DbSession, in_community

A = uuid4()
B = uuid4()
SETTING = "SELECT current_setting('app.community_id', true)"


@pytest.fixture
def probe(owner_engine: Engine, engine: Engine) -> Iterator[None]:
    app_user = DatabaseSettings().sqlalchemy_app_url().username
    with owner_engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE public.rls_probe (id uuid PRIMARY KEY, community_id uuid NOT NULL)")
        )
        connection.execute(
            text(
                "CREATE POLICY isolation ON public.rls_probe "
                "USING (community_id = "
                "NULLIF(current_setting('app.community_id', true), '')::uuid) "
                "WITH CHECK (community_id = "
                "NULLIF(current_setting('app.community_id', true), '')::uuid)"
            )
        )
        connection.execute(
            text(f'GRANT SELECT, INSERT, UPDATE, DELETE ON public.rls_probe TO "{app_user}"')
        )
        for community in (A, B):
            connection.execute(
                text("INSERT INTO public.rls_probe VALUES (:id, :c)"),
                {"id": uuid4(), "c": community},
            )
        connection.execute(text("ALTER TABLE public.rls_probe ENABLE ROW LEVEL SECURITY"))
        connection.execute(text("ALTER TABLE public.rls_probe FORCE ROW LEVEL SECURITY"))
    yield
    with owner_engine.begin() as connection:
        connection.execute(text("DROP TABLE public.rls_probe"))


def _factory(engine: Engine) -> sessionmaker[Session]:
    return make_session_factory(engine)


def _count(session: Session) -> int:
    return session.execute(text("SELECT count(*) FROM public.rls_probe")).scalar_one()


def _insert(session: Session, community: UUID) -> None:
    session.execute(
        text("INSERT INTO public.rls_probe VALUES (:id, :c)"), {"id": uuid4(), "c": community}
    )


def _set(session: Session, community: UUID) -> None:
    from mi_conjunto.shared.adapters.community_context import set_community_context

    set_community_context(session, community)


@pytest.mark.usefixtures("probe")
def test_without_context_nothing_is_read_or_written(engine: Engine) -> None:
    with _factory(engine)() as session:
        assert _count(session) == 0
        with pytest.raises(DBAPIError):
            _insert(session, A)


@pytest.mark.usefixtures("probe")
def test_context_a_sees_only_a_even_without_a_filter(engine: Engine) -> None:
    with _factory(engine)() as session:
        _set(session, A)
        rows = session.execute(text("SELECT community_id FROM public.rls_probe")).scalars().all()
    assert rows == [A]


@pytest.mark.usefixtures("probe")
def test_insert_with_another_community_is_rejected(engine: Engine) -> None:
    with _factory(engine)() as session:
        _set(session, A)
        _insert(session, A)
        with pytest.raises(DBAPIError):
            _insert(session, B)


@pytest.mark.usefixtures("probe")
def test_update_cannot_move_a_row_to_another_community(engine: Engine) -> None:
    with _factory(engine)() as session:
        _set(session, A)
        with pytest.raises(DBAPIError):
            session.execute(text("UPDATE public.rls_probe SET community_id = :b"), {"b": B})
        session.rollback()
        _set(session, A)
        updated = session.execute(
            text("UPDATE public.rls_probe SET community_id = :a WHERE community_id = :b"),
            {"a": A, "b": B},
        )
        assert isinstance(updated, CursorResult)
        assert updated.rowcount == 0


@pytest.mark.parametrize("end", ["commit", "rollback"])
@pytest.mark.usefixtures("probe")
def test_pool_of_one_never_leaks_the_previous_community(end: str) -> None:
    url = DatabaseSettings().sqlalchemy_app_url()
    pooled = create_engine(
        url.set(database=f"{DatabaseSettings().sqlalchemy_url().database}_test"),
        pool_size=1,
        max_overflow=0,
    )
    try:
        factory = _factory(pooled)
        seen: list[tuple[str | None, int]] = []
        for community in (A, B, None):
            with factory() as session:
                if community is not None:
                    _set(session, community)
                seen.append((session.execute(text(SETTING)).scalar_one(), _count(session)))
                getattr(session, end)()
        with pooled.connect() as raw:
            assert raw.execute(text(SETTING)).scalar_one() in (None, "")
    finally:
        pooled.dispose()
    assert seen[0] == (str(A), 1)
    assert seen[1] == (str(B), 1)
    assert seen[2][0] in (None, "")
    assert seen[2][1] == 0


@pytest.mark.usefixtures("probe")
def test_context_is_reapplied_after_a_mid_request_commit(engine: Engine) -> None:
    with _factory(engine)() as session:
        _set(session, A)
        _insert(session, A)
        session.commit()
        assert session.execute(text(SETTING)).scalar_one() == str(A)
        assert _count(session) == 2
        session.rollback()
        assert _count(session) == 2


@pytest.mark.usefixtures("probe")
def test_cleared_context_fails_closed_on_the_next_transaction(engine: Engine) -> None:
    from mi_conjunto.shared.adapters.community_context import clear_community_context

    with _factory(engine)() as session:
        _set(session, A)
        session.commit()
        clear_community_context(session)
        assert _count(session) == 0


def _app(session_factory: sessionmaker[Session]) -> TestClient:
    app = FastAPI()
    app.state.session_factory = session_factory

    @app.get("/communities/{community_id}/probe")
    def read(community_id: CommunityContext, session: DbSession) -> dict[str, int]:
        return {"rows": _count(session)}

    return TestClient(app)


@pytest.mark.usefixtures("probe")
def test_route_dependency_sets_the_context_and_rejects_invalid_ids(engine: Engine) -> None:
    client = _app(_factory(engine))
    ok = client.get(f"/communities/{A}/probe")
    assert (ok.status_code, ok.json()) == (200, {"rows": 1})
    bad = client.get("/communities/1'); DROP TABLE x;--/probe")
    assert bad.status_code == 422


@pytest.mark.usefixtures("probe")
def test_id_is_a_bound_parameter(engine: Engine) -> None:
    captured: list[tuple[str, object]] = []

    def capture(
        connection: object, cursor: object, statement: str, parameters: object, *_: object
    ) -> None:
        captured.append((statement, parameters))

    event.listen(engine, "before_cursor_execute", capture)
    try:
        with _factory(engine)() as session:
            _set(session, A)
    finally:
        event.remove(engine, "before_cursor_execute", capture)

    carrying = [(sql, params) for sql, params in captured if str(A) in repr(params)]
    assert carrying
    assert all(str(A) not in sql for sql, _ in captured)


@pytest.mark.usefixtures("probe")
def test_in_community_walks_communities_and_leaves_none_set_behind(engine: Engine) -> None:
    with _factory(engine)() as session:
        with in_community(session, A):
            seen_in_a = _count(session)
            _insert(session, A)
            assert _count(session) == seen_in_a + 1
        assert _count(session) == 0  # nothing is set once it exits
        with in_community(session, B):
            assert session.execute(
                text("SELECT DISTINCT community_id FROM public.rls_probe")
            ).scalars().all() == [B]
        with pytest.raises(DBAPIError):
            _insert(session, A)


@pytest.mark.usefixtures("probe")
def test_in_community_clears_the_context_even_when_the_body_raises(engine: Engine) -> None:
    with _factory(engine)() as session:
        with pytest.raises(RuntimeError), in_community(session, A):
            raise RuntimeError("boom")
        assert INFO_KEY not in session.info
        assert _count(session) == 0


@pytest.mark.usefixtures("probe")
def test_in_community_lets_a_database_error_of_the_body_surface_unchanged(
    engine: Engine,
) -> None:
    with _factory(engine)() as session:
        with pytest.raises(DBAPIError) as raised, in_community(session, A):
            _insert(session, B)  # refused by the policy: aborts the transaction
        assert "row-level security" in str(raised.value)


ACCOUNT_SETTING = "SELECT current_setting('app.account_id', true)"


def test_the_account_context_is_transaction_local_and_survives_a_mid_request_commit(
    engine: Engine,
) -> None:
    who = uuid4()
    with _factory(engine)() as session:
        set_account_context(session, who)
        assert session.execute(text(ACCOUNT_SETTING)).scalar_one() == str(who)
        session.commit()
        assert session.execute(text(ACCOUNT_SETTING)).scalar_one() == str(who)  # re-applied
        clear_account_context(session)
        session.commit()
        assert session.execute(text(ACCOUNT_SETTING)).scalar_one() in (None, "")


def test_the_account_context_never_leaks_to_the_next_request_of_a_pooled_connection(
    engine: Engine,
) -> None:
    factory = _factory(engine)
    with factory() as first:
        set_account_context(first, uuid4())
        first.execute(text("SELECT 1"))
    with factory() as second:  # a new session, maybe the same pooled connection
        assert second.execute(text(ACCOUNT_SETTING)).scalar_one() in (None, "")
