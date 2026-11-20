"""Database fixtures for integration tests. Unit tests never touch them.

The first integration test of a run recreates `<POSTGRES_DB>_test` and applies
every migration to it, so the migrations themselves are tested on each run and
the development data is never touched. After each test every table is emptied:
concurrency tests use several connections, so a rolled-back transaction per
test would not isolate them.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import argon2
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import URL, Connection, Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.database import (
    METADATA,
    create_app_db_engine,
    create_db_engine,
    make_session_factory,
)
from mi_conjunto.identity.adapters.argon2_hasher import Argon2PasswordHasher
from mi_conjunto.identity.adapters.jwt_tokens import JwtAccessTokens
from mi_conjunto.identity.adapters.postgres import (
    PostgresAccountRepository,
    PostgresPlatformAdministrators,
)
from mi_conjunto.identity.adapters.web import IdentityServices
from mi_conjunto.identity.application.authenticate import GrantPlatformAdministrator
from mi_conjunto.identity.application.open_account import OpenAccount, OpenAccountCommand
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.main import create_app
from mi_conjunto.settings import DatabaseSettings
from mi_conjunto.shared.api import ManualClock

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"
GRANTS_SQL = Path(__file__).resolve().parents[1] / "scripts" / "app-role-grants.sql"


def _alembic_config(connection: Connection) -> Config:
    config = Config(ALEMBIC_INI)
    config.attributes["connection"] = connection
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture(scope="session")
def alembic_config() -> Callable[[Connection], Config]:
    return _alembic_config


@pytest.fixture(scope="session")
def test_database_url() -> URL:
    base = DatabaseSettings().sqlalchemy_url()
    name = f"{base.database}_test"
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            connection.execute(text(f'CREATE DATABASE "{name}"'))
    finally:
        admin.dispose()
    return base.set(database=name)


@pytest.fixture(scope="session")
def owner_engine(test_database_url: URL) -> Iterator[Engine]:
    """The owner role: Alembic, test DDL and TRUNCATE. Never use it to exercise the app."""
    engine = create_db_engine(test_database_url)
    app_user = DatabaseSettings().sqlalchemy_app_url().username
    if not app_user:
        raise RuntimeError("The application URL has no user: set APP_POSTGRES_USER or the URL.")
    with engine.begin() as connection:
        # The very SQL scripts/create-app-role.sh runs, so tests and deployment cannot drift.
        connection.execute(
            text("SELECT set_config('app.role_name', :name, true)"), {"name": app_user}
        )
        connection.connection.cursor().execute(GRANTS_SQL.read_text(encoding="utf-8"))
        command.upgrade(_alembic_config(connection), "head")
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def engine(owner_engine: Engine, test_database_url: URL) -> Iterator[Engine]:
    """The application role (no BYPASSRLS), like the API in production."""
    app_url = DatabaseSettings().sqlalchemy_app_url().set(database=test_database_url.database)
    engine = create_app_db_engine(app_url)
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(engine: Engine, owner_engine: Engine) -> Iterator[sessionmaker[Session]]:
    yield make_session_factory(engine)
    tables = ", ".join(
        f'"{table.schema}"."{table.name}"'
        for metadata in METADATA
        for table in metadata.tables.values()
    )
    with owner_engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} CASCADE"))


CHEAP_ARGON2 = argon2.PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
TEST_JWT_SECRET = "test-only-secret-that-is-long-enough-for-hs256"
PASSWORD = "correct horse battery staple"
START = datetime(2026, 3, 1, 15, tzinfo=UTC)


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock(START)


@pytest.fixture
def client(session_factory: sessionmaker[Session], clock: ManualClock) -> TestClient:
    app = create_app()
    app.state.session_factory = session_factory
    app.state.clock = clock
    app.state.identity = IdentityServices(
        hasher=Argon2PasswordHasher(CHEAP_ARGON2), tokens=JwtAccessTokens(TEST_JWT_SECRET)
    )
    # Not entered as a context manager: the real lifespan and its settings never run.
    return TestClient(app)


@pytest.fixture
def open_account(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> Callable[..., AccountId]:

    def open_(
        email: str = "ana@example.com",
        password: str = PASSWORD,
        *,
        administrator: bool = False,
    ) -> AccountId:
        with session_factory.begin() as session:
            accounts = PostgresAccountRepository(session)
            account = OpenAccount(accounts, Argon2PasswordHasher(CHEAP_ARGON2), clock)(
                OpenAccountCommand(email=email, full_name="Ana Gómez", password=password)
            )
            if administrator:
                administrators = PostgresPlatformAdministrators(session)
                GrantPlatformAdministrator(accounts, administrators, clock)(account.id)
        return account.id

    return open_


@pytest.fixture
def auth_headers(client: TestClient) -> Callable[..., dict[str, str]]:

    def login(email: str = "ana@example.com", password: str = PASSWORD) -> dict[str, str]:
        response = client.post("/identity/token", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return login
