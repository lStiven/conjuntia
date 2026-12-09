"""End-to-end fixtures: a real `uvicorn` process over its own database.

These tests are opt-in (`just e2e`, which sets `E2E=1`); a plain `just test` collects none of
them. They never touch `<POSTGRES_DB>` or `<POSTGRES_DB>_test`: the first test of a run
recreates `<POSTGRES_DB>_e2e`, applies the grants and every migration, and starts the API
against it as the application role, exactly like production (real argon2 cost, real clock,
real HTTP). DynamoDB Local gets two tables of its own per run (gate log and delivery log),
deleted at the end. Everything a test needs is created through the API; the only exception is
the first platform administrator, opened with the same use cases
`scripts/create_platform_admin.py` uses.

Sessions sharing one checkout must not run this suite at the same time: it owns `_e2e`.
"""

from __future__ import annotations

import fcntl
import os
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from httpx2 import Client, TransportError
from pydantic import SecretStr
from sqlalchemy import URL, Engine, create_engine, text
from tests.e2e.helpers import (
    PASSWORD,
    Community,
    Platform,
    bearer,
    build_community,
    login,
    unique_email,
)

from mi_conjunto.database import create_db_engine, create_dynamodb_client, make_session_factory
from mi_conjunto.gatehouse.api import create_gate_log_table
from mi_conjunto.identity.adapters.argon2_hasher import Argon2PasswordHasher
from mi_conjunto.identity.adapters.postgres import (
    PostgresAccountRepository,
    PostgresPlatformAdministrators,
)
from mi_conjunto.identity.application.authenticate import GrantPlatformAdministrator
from mi_conjunto.identity.application.open_account import OpenAccount, OpenAccountCommand
from mi_conjunto.notifications.adapters.dynamodb_delivery_log import create_delivery_log_table
from mi_conjunto.settings import (
    DatabaseSettings,
    InvitationSettings,
    JobRunnerSettings,
    NotificationSettings,
    SessionSettings,
)
from mi_conjunto.shared.api import SystemClock

if TYPE_CHECKING:
    from types_boto3_dynamodb.client import DynamoDBClient

ROOT = Path(__file__).resolve().parents[2]
GRANTS_SQL = ROOT / "scripts" / "app-role-grants.sql"
LOCAL_DYNAMODB = "http://dynamodb:8000"  # the dev container's, as the gatehouse tests use
LOCK_FILE = Path(tempfile.gettempdir()) / "mi_conjunto_e2e_database.lock"

if not os.environ.get("E2E"):
    # Not selected: leave the whole directory uncollected, so `just test` never starts a server.
    collect_ignore_glob = ["*"]


@dataclass(frozen=True, slots=True)
class Server:
    """A running API and what the tests need to talk to it and to look at its data."""

    base_url: str
    owner_engine: Engine  # the owner role: read-only checks of what the API wrote
    database: str
    web_origin: str
    # Out of the repr: a failing assertion that mentions `server` must not print them.
    invitation_secret: str = field(repr=False)
    job_runner_secret: str = field(repr=False)
    app_url: URL
    log_path: Path  # everything the server printed, for the leak checks
    dynamodb: DynamoDBClient
    gate_log_table: str


@dataclass(frozen=True, slots=True)
class Stack:
    """What one run owns: the migrated database and the DynamoDB tables."""

    owner_url: URL
    owner_engine: Engine
    database: str
    app_url: URL
    worker_url: URL
    dynamodb_settings: NotificationSettings
    dynamodb: DynamoDBClient
    gate_log_table: str
    delivery_log_table: str
    logs: Path


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _recreate_database() -> tuple[URL, str]:
    base = DatabaseSettings().sqlalchemy_url()
    name = f"{base.database}_e2e"
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            connection.execute(text(f'CREATE DATABASE "{name}"'))
    finally:
        admin.dispose()
    return base.set(database=name), name


def _migrate(owner_engine: Engine) -> None:
    app_user = DatabaseSettings().sqlalchemy_app_url().username
    assert app_user, "The application URL has no user: set APP_POSTGRES_USER or the URL."
    with owner_engine.begin() as connection:
        # The very SQL scripts/create-app-role.sh runs, so this suite and deployment cannot drift.
        connection.execute(
            text("SELECT set_config('app.role_name', :name, true)"), {"name": app_user}
        )
        connection.connection.cursor().execute(GRANTS_SQL.read_text(encoding="utf-8"))
        config = Config(ROOT / "alembic.ini")
        config.attributes["connection"] = connection
        config.attributes["configure_logger"] = False
        command.upgrade(config, "head")


def _local_dynamodb_settings() -> NotificationSettings:
    settings = NotificationSettings()
    return settings.model_copy(
        update={
            "dynamodb_endpoint_url": settings.dynamodb_endpoint_url or LOCAL_DYNAMODB,
            "aws_access_key_id": settings.aws_access_key_id or SecretStr("local"),
            "aws_secret_access_key": settings.aws_secret_access_key or SecretStr("local"),
        }
    )


def _wait_until_healthy(base_url: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 30
    with Client(base_url=base_url, timeout=2) as probe:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"uvicorn exited early with code {process.returncode}")
            try:
                if probe.get("/health").status_code == 200:
                    return
            except TransportError:  # not listening yet
                pass
            time.sleep(0.2)
    raise RuntimeError("The API did not answer /health within 30 seconds")


@pytest.fixture(scope="session")
def e2e_lock() -> Iterator[None]:
    """One run at a time: a second `just e2e` would drop `_e2e` under the first. It waits here
    until the first ends (the operating system releases the lock if that run dies)."""
    with LOCK_FILE.open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.write(2, b"\nAnother e2e run holds the e2e database; waiting for it to end...\n")
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield
        fcntl.flock(lock, fcntl.LOCK_UN)


@pytest.fixture(scope="session")
def stack(e2e_lock: None, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Stack]:
    owner_url, name = _recreate_database()
    owner_engine = create_db_engine(owner_url)
    _migrate(owner_engine)
    settings = DatabaseSettings()
    dynamodb_settings = _local_dynamodb_settings()
    dynamodb = create_dynamodb_client(dynamodb_settings)
    suffix = uuid4().hex[:12]
    gate_log_table, delivery_log_table = f"e2e_gate_log_{suffix}", f"e2e_delivery_log_{suffix}"
    created: list[str] = []
    try:
        create_gate_log_table(dynamodb, gate_log_table)
        created.append(gate_log_table)
        create_delivery_log_table(dynamodb, delivery_log_table)
        created.append(delivery_log_table)
        yield Stack(
            owner_url=owner_url,
            owner_engine=owner_engine,
            database=name,
            app_url=settings.sqlalchemy_app_url().set(database=name),
            worker_url=settings.sqlalchemy_worker_url().set(database=name),
            dynamodb_settings=dynamodb_settings,
            dynamodb=dynamodb,
            gate_log_table=gate_log_table,
            delivery_log_table=delivery_log_table,
            logs=tmp_path_factory.mktemp("server-logs"),
        )
    finally:
        for table in created:
            dynamodb.delete_table(TableName=table)
        owner_engine.dispose()


@contextmanager
def launch(stack: Stack, overrides: Mapping[str, str] | None = None) -> Iterator[Server]:
    """Start one `uvicorn` over the run's database; stopped (and its port freed) on exit."""
    dynamo = stack.dynamodb_settings
    key_id, secret = dynamo.aws_access_key_id, dynamo.aws_secret_access_key
    environment = {
        **os.environ,
        # The documented overrides: the API reads these before POSTGRES_* / APP_POSTGRES_*.
        "DATABASE_URL": stack.owner_url.render_as_string(hide_password=False),
        "APP_DATABASE_URL": stack.app_url.render_as_string(hide_password=False),
        "WORKER_DATABASE_URL": stack.worker_url.render_as_string(hide_password=False),
        # Direct to the API, with no web proxy in front: the cookie path is the bare one.
        "REFRESH_COOKIE_PATH": "/identity",
        # Every line reaches the log file at once, so the leak checks read what was printed.
        "PYTHONUNBUFFERED": "1",
        "DYNAMODB_ENDPOINT_URL": dynamo.dynamodb_endpoint_url or LOCAL_DYNAMODB,
        "AWS_ACCESS_KEY_ID": key_id.get_secret_value() if key_id else "local",
        "AWS_SECRET_ACCESS_KEY": secret.get_secret_value() if secret else "local",
        "GATE_LOG_TABLE": stack.gate_log_table,
        "DELIVERY_LOG_TABLE": stack.delivery_log_table,
        **(overrides or {}),
    }
    port = _free_port()
    log_path = stack.logs / f"uvicorn-{port}.log"
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "mi_conjunto.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "info",  # access lines too: the leak checks read them
            ],
            cwd=ROOT,
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        base_url = f"http://127.0.0.1:{port}"
        try:
            _wait_until_healthy(base_url, process)
            yield Server(
                base_url=base_url,
                owner_engine=stack.owner_engine,
                database=stack.database,
                web_origin=SessionSettings().web_base_url,  # pyright: ignore[reportCallIssue]
                invitation_secret=InvitationSettings().invitation_secret.get_secret_value(),
                job_runner_secret=JobRunnerSettings().job_runner_secret.get_secret_value(),
                app_url=stack.app_url,
                log_path=log_path,
                dynamodb=stack.dynamodb,
                gate_log_table=environment["GATE_LOG_TABLE"],
            )
        finally:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()


@pytest.fixture(scope="session")
def server(stack: Stack) -> Iterator[Server]:
    with launch(stack) as running:
        yield running


@pytest.fixture
def start_server(stack: Stack) -> Callable[..., AbstractContextManager[Server]]:
    """Another server over the same database, with its own settings: for resilience tests
    (a restart, a missing DynamoDB table) that must not disturb the shared one."""

    def start(**overrides: str) -> AbstractContextManager[Server]:
        return launch(stack, overrides)

    return start


@pytest.fixture
def captured_logs(server: Server) -> Callable[[], str]:
    """What the shared server printed since this test started (for the leak checks)."""
    start = server.log_path.stat().st_size

    def read() -> str:
        with server.log_path.open("rb") as log:
            log.seek(start)
            return log.read().decode("utf-8", errors="replace")

    return read


@pytest.fixture
def api(server: Server) -> Iterator[Client]:
    """A fresh client per test: no cookie or header survives from one test to the next."""
    with Client(base_url=server.base_url, timeout=30) as client:
        yield client


def open_platform_admin(server: Server) -> str:
    """Opens a platform administrator, the one thing not created through the API (the same use
    cases `scripts/create_platform_admin.py` runs, as the application role); returns its email."""
    email = unique_email("admin")
    engine = create_db_engine(server.app_url)
    try:
        with make_session_factory(engine).begin() as session:
            accounts = PostgresAccountRepository(session)
            account = OpenAccount(accounts, Argon2PasswordHasher(), SystemClock())(
                OpenAccountCommand(email=email, full_name="Admin E2E", password=PASSWORD)
            )
            GrantPlatformAdministrator(
                accounts, PostgresPlatformAdministrators(session), SystemClock()
            )(account.id)
    finally:
        engine.dispose()
    return email


@pytest.fixture(scope="session")
def platform_email(server: Server) -> str:
    """One platform administrator for the whole run."""
    return open_platform_admin(server)


@pytest.fixture
def platform(api: Client, platform_email: str) -> Platform:
    """Logged in per test: an access token lasts 15 minutes, a full run longer."""
    answer = login(api, platform_email)
    assert answer.status_code == 200, answer.text
    return Platform(email=platform_email, headers=bearer(answer.json()["access_token"]))


@pytest.fixture
def community(api: Client, server: Server, platform: Platform) -> Callable[..., Community]:
    """A community built through the API: a community administrator who is not the platform's,
    units loaded by CSV, and optionally owners with accounts."""

    def build(units: int = 3, owners: int = 1) -> Community:
        return build_community(api, server.invitation_secret, platform, units=units, owners=owners)

    return build
