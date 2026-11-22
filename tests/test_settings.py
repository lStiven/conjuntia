"""DatabaseSettings: where the database is, according to the environment and the local .env."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError

from mi_conjunto.settings import AuthSettings, DatabaseSettings

VARIABLES = (
    "DATABASE_URL",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_DB",
    "POSTGRES_HOST",
    "APP_DATABASE_URL",
    "APP_POSTGRES_USER",
    "APP_POSTGRES_PASSWORD",
)
PASSWORD = "p@ss:word"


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
    url = DatabaseSettings(_env_file=None).sqlalchemy_url()
    assert url.drivername == "postgresql+psycopg"
    assert (url.host, url.port, url.database) == ("db.example.com", 6543, "x")


@pytest.mark.usefixtures("postgres_env")
def test_postgres_variables_build_the_url() -> None:
    url = DatabaseSettings(_env_file=None).sqlalchemy_url()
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
    assert DatabaseSettings(_env_file=None).sqlalchemy_url().host == "localhost"


def test_missing_variables_are_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_USER", "app")
    with pytest.raises(ValidationError, match="POSTGRES_PASSWORD, POSTGRES_DB"):
        DatabaseSettings(_env_file=None)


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
    url = DatabaseSettings(_env_file=env_file).sqlalchemy_url()
    assert (url.username, url.password, url.host) == ("from_env", "secret", "postgres")


@pytest.mark.usefixtures("postgres_env")
def test_printing_the_settings_never_shows_a_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", f"postgresql://u:{PASSWORD}@db/x")
    settings = DatabaseSettings(_env_file=None)
    assert PASSWORD not in repr(settings)
    assert PASSWORD not in str(settings.model_dump())


@pytest.mark.usefixtures("postgres_env")
def test_settings_cannot_change_once_loaded() -> None:
    settings = DatabaseSettings(_env_file=None)
    with pytest.raises(ValidationError, match="frozen"):
        settings.postgres_host = "elsewhere"  # type: ignore[misc]  # proving it is frozen


def test_auth_settings_refuse_to_load_without_a_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(ValidationError, match="JWT_SECRET needs at least 32 characters"):
        AuthSettings(_env_file=None)


def test_auth_settings_need_a_long_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(ValidationError, match="at least 32 characters"):
        AuthSettings(_env_file=None)


def test_auth_settings_hide_the_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "s" * 40
    monkeypatch.setenv("JWT_SECRET", secret)
    settings = AuthSettings(_env_file=None)
    assert settings.jwt_secret.get_secret_value() == secret
    assert secret not in repr(settings)


@pytest.mark.usefixtures("postgres_env")
def test_app_role_url_reuses_host_and_database_with_its_own_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_POSTGRES_USER", "runtime")
    monkeypatch.setenv("APP_POSTGRES_PASSWORD", "other-secret")
    url = DatabaseSettings(_env_file=None).sqlalchemy_app_url()
    assert (url.username, url.password, url.host, url.database) == (
        "runtime",
        "other-secret",
        "postgres",
        "mi",
    )


@pytest.mark.usefixtures("postgres_env")
def test_app_database_url_wins_over_the_app_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_DATABASE_URL", "postgres://r:p@db.example.com:6543/x")
    url = DatabaseSettings(_env_file=None).sqlalchemy_app_url()
    assert (url.drivername, url.username, url.host) == ("postgresql+psycopg", "r", "db.example.com")


@pytest.mark.usefixtures("postgres_env")
def test_app_role_is_required_only_when_asked_for() -> None:
    settings = DatabaseSettings(_env_file=None)
    settings.sqlalchemy_url()
    with pytest.raises(ValueError, match="APP_POSTGRES_USER"):
        settings.sqlalchemy_app_url()


@pytest.mark.usefixtures("postgres_env")
def test_app_role_cannot_be_the_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_POSTGRES_USER", "app")
    monkeypatch.setenv("APP_POSTGRES_PASSWORD", "x")
    with pytest.raises(ValueError, match="must differ"):
        DatabaseSettings(_env_file=None).sqlalchemy_app_url()
