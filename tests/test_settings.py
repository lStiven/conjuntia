"""DatabaseSettings: where the database is, according to the environment and the local .env."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError
from pydantic_settings import BaseSettings

from mi_conjunto.settings import (
    AuthSettings,
    DatabaseSettings,
    GatehouseSettings,
    InvitationSettings,
    JobRunnerSettings,
    SessionSettings,
)

VARIABLES = (
    "DATABASE_URL",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_DB",
    "POSTGRES_HOST",
    "APP_DATABASE_URL",
    "APP_POSTGRES_USER",
    "APP_POSTGRES_PASSWORD",
    "WORKER_DATABASE_URL",
    "WORKER_POSTGRES_USER",
    "WORKER_POSTGRES_PASSWORD",
    "JOB_RUNNER_SECRET",
    "WEB_BASE_URL",
    "REFRESH_COOKIE_PATH",
)
PASSWORD = "p@ss:word"


def load[S: BaseSettings](settings: type[S], env_file: Path | None = None) -> S:
    """Build settings from the environment and the given `.env` (none by default, never the
    repository's own).

    Pyright drops `_env_file` (and the required fields a missing variable would fill) from a
    subclass's synthesized `__init__`; through `BaseSettings` itself both are accepted."""
    return settings(_env_file=env_file)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """CI and the dev container define some of these: each test starts from none."""
    for name in VARIABLES:
        monkeypatch.delenv(name, raising=False)
    yield


@pytest.fixture
def postgres_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_USER", "app")
    monkeypatch.setenv("POSTGRES_PASSWORD", PASSWORD)
    monkeypatch.setenv("POSTGRES_DB", "mi")


def test_database_url_wins_and_gets_the_psycopg_driver(
    monkeypatch: pytest.MonkeyPatch, postgres_env: None
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@db.example.com:6543/x")
    url = load(DatabaseSettings).sqlalchemy_url()
    assert url.drivername == "postgresql+psycopg"
    assert (url.host, url.port, url.database) == ("db.example.com", 6543, "x")


@pytest.mark.usefixtures("postgres_env")
def test_postgres_variables_build_the_url() -> None:
    url = load(DatabaseSettings).sqlalchemy_url()
    assert (url.username, url.password, url.host, url.port, url.database) == (
        "app",
        PASSWORD,
        "postgres",
        5432,
        "mi",
    )


@pytest.mark.usefixtures("postgres_env")
def test_postgres_host_can_be_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_HOST", "localhost")
    assert load(DatabaseSettings).sqlalchemy_url().host == "localhost"


def test_missing_variables_are_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_USER", "app")
    with pytest.raises(ValidationError, match="POSTGRES_PASSWORD, POSTGRES_DB"):
        load(DatabaseSettings)


def test_the_environment_wins_over_the_env_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# local values\nPOSTGRES_USER=from_file\nPOSTGRES_PASSWORD='secret'\n"
        "POSTGRES_DB=mi\nPOSTGRES_HOST=\nDYNAMODB_PORT=8001\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("POSTGRES_USER", "from_env")
    url = load(DatabaseSettings, env_file).sqlalchemy_url()
    assert (url.username, url.password, url.host) == ("from_env", "secret", "postgres")


@pytest.mark.usefixtures("postgres_env")
def test_printing_the_settings_never_shows_a_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", f"postgresql://u:{PASSWORD}@db/x")
    settings = load(DatabaseSettings)
    assert PASSWORD not in repr(settings)
    assert PASSWORD not in str(settings.model_dump())


@pytest.mark.usefixtures("postgres_env")
def test_settings_cannot_change_once_loaded() -> None:
    settings = load(DatabaseSettings)
    with pytest.raises(ValidationError, match="frozen"):
        settings.postgres_host = "elsewhere"  # type: ignore[misc]  # proving it is frozen


def test_auth_settings_refuse_to_load_without_a_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(ValidationError, match="JWT_SECRET needs at least 32 characters"):
        load(AuthSettings)


def test_auth_settings_need_a_long_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(ValidationError, match="at least 32 characters"):
        load(AuthSettings)


def test_auth_settings_hide_the_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "s" * 40
    monkeypatch.setenv("JWT_SECRET", secret)
    settings = load(AuthSettings)
    assert settings.jwt_secret.get_secret_value() == secret
    assert secret not in repr(settings)


@pytest.mark.usefixtures("postgres_env")
def test_app_role_url_reuses_host_and_database_with_its_own_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_POSTGRES_USER", "runtime")
    monkeypatch.setenv("APP_POSTGRES_PASSWORD", "other-secret")
    url = load(DatabaseSettings).sqlalchemy_app_url()
    assert (url.username, url.password, url.host, url.database) == (
        "runtime",
        "other-secret",
        "postgres",
        "mi",
    )


@pytest.mark.usefixtures("postgres_env")
def test_app_database_url_wins_over_the_app_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_DATABASE_URL", "postgres://r:p@db.example.com:6543/x")
    url = load(DatabaseSettings).sqlalchemy_app_url()
    assert (url.drivername, url.username, url.host) == ("postgresql+psycopg", "r", "db.example.com")


@pytest.mark.usefixtures("postgres_env")
def test_app_role_is_required_only_when_asked_for() -> None:
    settings = load(DatabaseSettings)
    settings.sqlalchemy_url()
    with pytest.raises(ValueError, match="APP_POSTGRES_USER"):
        settings.sqlalchemy_app_url()


@pytest.mark.usefixtures("postgres_env")
def test_app_role_cannot_be_the_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_POSTGRES_USER", "app")
    monkeypatch.setenv("APP_POSTGRES_PASSWORD", "x")
    with pytest.raises(ValueError, match="must differ"):
        load(DatabaseSettings).sqlalchemy_app_url()


@pytest.fixture
def app_role_env(monkeypatch: pytest.MonkeyPatch, postgres_env: None) -> None:
    monkeypatch.setenv("APP_POSTGRES_USER", "runtime")
    monkeypatch.setenv("APP_POSTGRES_PASSWORD", "other-secret")


@pytest.mark.usefixtures("app_role_env")
def test_worker_role_url_reuses_host_and_database_with_its_own_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WORKER_POSTGRES_USER", "jobs")
    monkeypatch.setenv("WORKER_POSTGRES_PASSWORD", "worker-secret")
    url = load(DatabaseSettings).sqlalchemy_worker_url()
    assert (url.username, url.password, url.host, url.database) == (
        "jobs",
        "worker-secret",
        "postgres",
        "mi",
    )


@pytest.mark.usefixtures("app_role_env")
def test_worker_database_url_wins_over_the_worker_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WORKER_DATABASE_URL", "postgres://w:p@db.example.com:6543/x")
    url = load(DatabaseSettings).sqlalchemy_worker_url()
    assert (url.drivername, url.username, url.host) == ("postgresql+psycopg", "w", "db.example.com")


@pytest.mark.usefixtures("app_role_env")
def test_worker_role_variables_are_required_when_asked_for() -> None:
    with pytest.raises(ValueError, match="WORKER_POSTGRES_USER or WORKER_POSTGRES_PASSWORD"):
        load(DatabaseSettings).sqlalchemy_worker_url()


@pytest.mark.usefixtures("app_role_env")
@pytest.mark.parametrize("user", ["app", "runtime"])
def test_worker_role_must_differ_from_the_owner_and_the_app_role(
    monkeypatch: pytest.MonkeyPatch, user: str
) -> None:
    monkeypatch.setenv("WORKER_POSTGRES_USER", user)
    monkeypatch.setenv("WORKER_POSTGRES_PASSWORD", "worker-secret")
    with pytest.raises(ValueError, match="must differ from the owner and application roles"):
        load(DatabaseSettings).sqlalchemy_worker_url()


def test_job_runner_settings_need_a_long_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOB_RUNNER_SECRET", "short")
    with pytest.raises(ValidationError, match="JOB_RUNNER_SECRET needs at least 32 characters"):
        load(JobRunnerSettings)


def test_job_runner_settings_hide_the_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "j" * 40
    monkeypatch.setenv("JOB_RUNNER_SECRET", secret)
    settings = load(JobRunnerSettings)
    assert settings.job_runner_secret.get_secret_value() == secret
    assert secret not in repr(settings)


def test_session_settings_refuse_to_load_without_the_web_origin() -> None:
    with pytest.raises(ValidationError, match="web_base_url"):
        load(SessionSettings)


@pytest.mark.parametrize(
    "origin", ["localhost:5173", "https://app.example/", "https://app.example/path", "ftp://x.y"]
)
def test_the_web_origin_is_a_scheme_and_a_host_only(
    monkeypatch: pytest.MonkeyPatch, origin: str
) -> None:
    monkeypatch.setenv("WEB_BASE_URL", origin)
    with pytest.raises(ValidationError):
        load(SessionSettings)


def test_session_settings_read_the_origin_and_default_the_cookie_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WEB_BASE_URL", "https://app.example")
    settings = load(SessionSettings)
    assert settings.web_base_url == "https://app.example"
    assert settings.refresh_cookie_path == "/api/identity"


def test_invitation_settings_need_a_long_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("INVITATION_SECRET", raising=False)
    with pytest.raises(ValidationError, match="INVITATION_SECRET needs at least 32 characters"):
        load(InvitationSettings)


def test_a_long_invitation_secret_loads_and_is_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INVITATION_SECRET", "s" * 40)
    settings = load(InvitationSettings)
    assert settings.invitation_secret.get_secret_value() == "s" * 40
    assert "s" * 40 not in repr(settings)


def test_gatehouse_settings_need_a_long_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GATEHOUSE_SECRET", raising=False)
    with pytest.raises(ValidationError, match="GATEHOUSE_SECRET needs at least 32 characters"):
        load(GatehouseSettings)
    monkeypatch.setenv("GATEHOUSE_SECRET", "short")
    with pytest.raises(ValidationError, match="GATEHOUSE_SECRET needs at least 32 characters"):
        load(GatehouseSettings)


def test_a_long_gatehouse_secret_loads_and_is_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEHOUSE_SECRET", "g" * 40)
    settings = load(GatehouseSettings)
    assert settings.gatehouse_secret.get_secret_value() == "g" * 40
    assert "g" * 40 not in repr(settings)
