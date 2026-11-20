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
