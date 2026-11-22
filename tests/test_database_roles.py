"""The API runs as a role that row-level security cannot be bypassed from (M4.1)."""

from typing import cast

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.settings import DatabaseSettings


def test_app_role_is_neither_superuser_nor_bypassrls(engine: Engine) -> None:
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        ).one()
    assert (row.rolsuper, row.rolbypassrls) == (False, False)


def test_app_engine_runs_as_the_app_role_not_the_owner(
    engine: Engine, owner_engine: Engine
) -> None:
    with engine.connect() as app, owner_engine.connect() as owner:
        app_user = app.execute(text("SELECT current_user")).scalar_one()
        owner_user = owner.execute(text("SELECT current_user")).scalar_one()
    assert app_user != owner_user


def test_app_role_has_dml_but_cannot_change_the_schema(engine: Engine) -> None:
    with engine.connect() as connection:
        can_create = connection.execute(
            text("SELECT has_schema_privilege(current_user, 'communities', 'CREATE')")
        ).scalar_one()
        can_write = connection.execute(
            text(
                "SELECT has_table_privilege(current_user, 'communities.community', "
                "'SELECT, INSERT, UPDATE, DELETE')"
            )
        ).scalar_one()
    assert (can_create, can_write) == (False, True)


def test_app_role_has_no_extra_table_privileges(engine: Engine) -> None:
    with engine.connect() as connection:
        extra = connection.execute(
            text(
                "SELECT p FROM unnest(ARRAY['TRUNCATE', 'REFERENCES', 'TRIGGER']) AS p "
                "WHERE has_table_privilege(current_user, 'communities.community', p)"
            )
        ).all()
    assert extra == []


def test_app_role_cannot_create_databases_or_roles(engine: Engine) -> None:
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname = current_user")
        ).one()
    assert (row.rolcreatedb, row.rolcreaterole) == (False, False)


def test_app_role_cannot_edit_the_alembic_version_table(engine: Engine) -> None:
    with engine.connect() as connection:
        granted = connection.execute(
            text(
                "SELECT p FROM unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE']) AS p "
                "WHERE has_table_privilege(current_user, 'public.alembic_version', p)"
            )
        ).all()
    assert granted == []


def test_sessions_and_requests_run_as_the_app_role(
    session_factory: sessionmaker[Session], client: TestClient, owner_engine: Engine
) -> None:
    with session_factory() as session:
        session_user = session.execute(text("SELECT current_user")).scalar_one()
    with owner_engine.connect() as owner:
        owner_user = owner.execute(text("SELECT current_user")).scalar_one()
    assert session_user == DatabaseSettings().sqlalchemy_app_url().username != owner_user
    with cast(FastAPI, client.app).state.session_factory() as request_session:
        request_user = request_session.execute(text("SELECT current_user")).scalar_one()
    assert request_user == session_user


def test_app_role_has_no_role_memberships(engine: Engine) -> None:
    # A membership (e.g. in the owner role) would let the app role SET ROLE past FORCE RLS.
    with engine.connect() as connection:
        count = connection.execute(
            text(
                "SELECT count(*) FROM pg_auth_members m "
                "JOIN pg_roles r ON r.oid = m.member WHERE r.rolname = current_user"
            )
        ).scalar_one()
    assert count == 0


# --- The job worker role (M5, approved 2026-11-22): BYPASSRLS, a few columns of one table ---


def test_worker_role_bypasses_rls_but_is_not_superuser(worker_engine: Engine) -> None:
    with worker_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole, rolreplication "
                "FROM pg_roles WHERE rolname = current_user"
            )
        ).one()
    assert tuple(row) == (False, True, False, False, False)


def test_worker_role_differs_from_the_owner_and_the_app_role(
    worker_engine: Engine, engine: Engine, owner_engine: Engine
) -> None:
    users = set()
    for each in (worker_engine, engine, owner_engine):
        with each.connect() as connection:
            users.add(connection.execute(text("SELECT current_user")).scalar_one())
    assert len(users) == 3


def test_worker_role_belongs_only_to_the_job_worker_group(worker_engine: Engine) -> None:
    with worker_engine.connect() as connection:
        groups = (
            connection.execute(
                text(
                    "SELECT g.rolname FROM pg_auth_members m "
                    "JOIN pg_roles r ON r.oid = m.member JOIN pg_roles g ON g.oid = m.roleid "
                    "WHERE r.rolname = current_user"
                )
            )
            .scalars()
            .all()
        )
        group = connection.execute(
            text(
                "SELECT rolcanlogin, rolsuper, rolbypassrls FROM pg_roles "
                "WHERE rolname = 'mi_conjunto_job_worker'"
            )
        ).one()
    assert groups == ["mi_conjunto_job_worker"]
    assert tuple(group) == (False, False, False)


def test_worker_role_privileges_are_only_the_queues_bookkeeping_columns(
    worker_engine: Engine,
) -> None:
    with worker_engine.connect() as connection:
        tables = (
            connection.execute(
                text(
                    "SELECT DISTINCT table_schema || '.' || table_name "
                    "FROM information_schema.table_privileges "
                    "WHERE grantee IN (current_user, 'mi_conjunto_job_worker', 'PUBLIC') "
                    "AND table_schema NOT IN ('pg_catalog', 'information_schema')"
                )
            )
            .scalars()
            .all()
        )
        columns = connection.execute(
            text(
                "SELECT privilege_type, column_name FROM information_schema.column_privileges "
                "WHERE grantee = 'mi_conjunto_job_worker' ORDER BY 1, 2"
            )
        ).all()
    assert tables == []  # no table-wide privilege anywhere
    assert [tuple(row) for row in columns] == [
        ("SELECT", "attempts"),
        ("SELECT", "community_id"),
        ("SELECT", "id"),
        ("SELECT", "run_after"),
        ("SELECT", "status"),
        ("UPDATE", "attempts"),
        ("UPDATE", "finished_at"),
        ("UPDATE", "last_error"),
        ("UPDATE", "run_after"),
        ("UPDATE", "status"),
    ]
