"""Database fixtures for integration tests. Unit tests never touch them.

The first integration test of a run recreates `<POSTGRES_DB>_test` and applies
every migration to it, so the migrations themselves are tested on each run and
the development data is never touched. After each test every table is emptied:
concurrency tests use several connections, so a rolled-back transaction per
test would not isolate them.
"""

from __future__ import annotations

import fcntl
import os
import resource
import sys
import tempfile
import threading
import traceback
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
    create_worker_db_engine,
    make_session_factory,
)
from mi_conjunto.gatehouse.api import GatehouseKeys
from mi_conjunto.identity.adapters.argon2_hasher import Argon2PasswordHasher
from mi_conjunto.identity.adapters.invitation_tokens import InvitationTokens
from mi_conjunto.identity.adapters.jwt_tokens import JwtAccessTokens
from mi_conjunto.identity.adapters.postgres import (
    PostgresAccountRepository,
    PostgresPlatformAdministrators,
)
from mi_conjunto.identity.adapters.session_cookie import RefreshCookie
from mi_conjunto.identity.adapters.web import IdentityServices
from mi_conjunto.identity.application.authenticate import GrantPlatformAdministrator
from mi_conjunto.identity.application.open_account import OpenAccount, OpenAccountCommand
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.main import create_app, subscribe_reactions
from mi_conjunto.settings import DatabaseSettings
from mi_conjunto.shared.adapters.events import EventBus
from mi_conjunto.shared.api import ManualClock

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"
LOCK_FILE = Path(tempfile.gettempdir()) / "mi_conjunto_test_database.lock"
GRANTS_SQL = Path(__file__).resolve().parents[1] / "scripts" / "app-role-grants.sql"

# The whole suite peaks near 0.6 GiB of address space. A runaway test (a loop that
# never ends and keeps allocating) must fail with MemoryError and a report, not get
# the process SIGKILLed by the OOM killer with no summary. Raise it with
# TEST_MEMORY_LIMIT_MB when a legitimate test needs more (each thread reserves stack and
# malloc arenas, so a concurrency test with a large fan-out may need it raised).
TEST_MEMORY_LIMIT_MB = int(os.environ.get("TEST_MEMORY_LIMIT_MB", "2048"))
# Set aside at start and released on MemoryError, so pytest has room to report it.
_reserve: list[bytearray] = []


def pytest_configure(config: pytest.Config) -> None:
    _, hard = resource.getrlimit(resource.RLIMIT_AS)
    limit = TEST_MEMORY_LIMIT_MB * 1024 * 1024
    if hard != resource.RLIM_INFINITY:
        limit = min(limit, hard)
    resource.setrlimit(resource.RLIMIT_AS, (limit, hard))
    _reserve.append(bytearray(128 * 1024 * 1024))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Iterator[None]:
    try:
        return (yield)
    except MemoryError as error:
        _reserve.clear()
        traceback.clear_frames(error.__traceback__)
        # A runaway background thread from an earlier test can be the real culprit.
        message = (
            f"TEST_MEMORY_LIMIT_MB={TEST_MEMORY_LIMIT_MB} exceeded while running {item.nodeid}; "
            f"live non-daemon threads: {_live_threads()}"
        )
        os.write(2, f"\n{message}\n".encode())  # visible even if the report fails
        pytest.exit(message, returncode=1)


_exit_status: list[int] = []


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    _exit_status.append(exitstatus)


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config: pytest.Config) -> None:
    # A test that leaves a non-daemon thread blocked would make the interpreter wait for it
    # forever after the report. Name the threads and leave without waiting.
    if leaked := _live_threads():
        sys.stdout.flush()  # os._exit skips the flush; a piped report would be lost
        sys.stderr.flush()
        os.write(2, f"\nthreads still running after the tests: {leaked}\n".encode())
        os._exit(_exit_status[-1] if _exit_status and _exit_status[-1] else 1)


def _live_threads() -> list[str]:
    return [
        thread.name
        for thread in threading.enumerate()
        if thread is not threading.main_thread() and thread.is_alive() and not thread.daemon
    ]


def _alembic_config(connection: Connection) -> Config:
    config = Config(ALEMBIC_INI)
    config.attributes["connection"] = connection
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture(scope="session")
def alembic_config() -> Callable[[Connection], Config]:
    return _alembic_config


@pytest.fixture(scope="session")
def test_database_lock() -> Iterator[None]:
    """One run at a time on `<POSTGRES_DB>_test`: it is recreated and truncated, so two runs at
    once (two sessions, or a hook and a manual run) wipe each other's data and fail at random.
    The second run waits here, with a note, until the first ends; the operating system releases
    the lock if that run dies."""
    with LOCK_FILE.open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.write(2, b"\nAnother test run holds the test database; waiting for it to end...\n")
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield
        fcntl.flock(lock, fcntl.LOCK_UN)


@pytest.fixture(scope="session")
def test_database_url(test_database_lock: None) -> URL:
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


@pytest.fixture(scope="session")
def worker_engine(owner_engine: Engine, test_database_url: URL) -> Iterator[Engine]:
    """The job worker role: BYPASSRLS, but only a few columns of shared.job (M5)."""
    url = DatabaseSettings().sqlalchemy_worker_url().set(database=test_database_url.database)
    engine = create_worker_db_engine(url)
    yield engine
    engine.dispose()


def _truncate_everything(owner_engine: Engine) -> None:
    tables = ", ".join(
        f'"{table.schema}"."{table.name}"'
        for metadata in METADATA
        for table in metadata.tables.values()
    )
    with owner_engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} CASCADE"))


@pytest.fixture
def session_factory(engine: Engine, owner_engine: Engine) -> Iterator[sessionmaker[Session]]:
    # Also before the test: a migration seeds the first login-attempt clean-up job (M7), and a
    # test of the migrations leaves it behind.
    _truncate_everything(owner_engine)
    yield make_session_factory(engine)
    _truncate_everything(owner_engine)


CHEAP_ARGON2 = argon2.PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
TEST_JWT_SECRET = "test-only-secret-that-is-long-enough-for-hs256"
INVITATION_TOKENS = InvitationTokens.from_secret("test-only-invitation-key-long-enough-xx")
PASSWORD = "correct horse battery staple"
START = datetime(2026, 3, 1, 15, tzinfo=UTC)
WEB_ORIGIN = "https://app.example.test"
# The cookie is always Secure: TestClient talks to https://testserver, so it travels back.
TEST_COOKIE = RefreshCookie(path="/identity", allowed_origin=WEB_ORIGIN)


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock(START)


@pytest.fixture
def client(session_factory: sessionmaker[Session], clock: ManualClock) -> TestClient:
    app = create_app()
    app.state.session_factory = session_factory
    app.state.clock = clock
    app.state.events = EventBus()
    subscribe_reactions(app.state.events, app.state.clock)  # the reactions the real start-up wires
    app.state.gatehouse_keys = GatehouseKeys.derive("g" * 40)
    app.state.identity = IdentityServices(
        hasher=Argon2PasswordHasher(CHEAP_ARGON2),
        tokens=JwtAccessTokens(TEST_JWT_SECRET),
        cookie=TEST_COOKIE,
        invitation_tokens=INVITATION_TOKENS,
        web_base_url=WEB_ORIGIN,
    )
    # Not entered as a context manager: the real lifespan and its settings never run.
    return TestClient(app, base_url="https://testserver")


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
