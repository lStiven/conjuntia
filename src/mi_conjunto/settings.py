"""Application settings, read and validated once from the environment.

Real environment variables win over the repository's `.env`, which only exists in
development. Only the composition root (main.py, database.py, Alembic) builds
Settings; modules never read the environment and receive what they need.
Credentials are `SecretStr`, so printing or logging the settings never shows them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, make_url

ENV_FILE: Final = Path(__file__).resolve().parents[2] / ".env"
DRIVER: Final = "postgresql+psycopg"
POSTGRES_PORT: Final = 5432
JWT_SECRET_MIN_LENGTH: Final = 32

COMMON = SettingsConfigDict(
    env_file=ENV_FILE,
    env_file_encoding="utf-8",
    env_ignore_empty=True,
    extra="ignore",
    frozen=True,
)


class DatabaseSettings(BaseSettings):
    model_config = COMMON

    database_url: SecretStr | None = None
    postgres_user: str | None = None
    postgres_password: SecretStr | None = None
    postgres_db: str | None = None
    postgres_host: str = "postgres"
    # Application role (DML only, no BYPASSRLS). The owner above runs Alembic and test DDL.
    app_database_url: SecretStr | None = None
    app_postgres_user: str | None = None
    app_postgres_password: SecretStr | None = None

    @model_validator(mode="after")
    def _database_is_defined(self) -> Self:
        if self.database_url is None:
            given = {
                "POSTGRES_USER": self.postgres_user,
                "POSTGRES_PASSWORD": self.postgres_password,
                "POSTGRES_DB": self.postgres_db,
            }
            missing = [name for name, value in given.items() if not value]
            if missing:
                raise ValueError(
                    f"Missing {', '.join(missing)}. Set DATABASE_URL or the POSTGRES_* "
                    "variables (see .env.example)."
                )
        return self

    def sqlalchemy_url(self) -> URL:
        if self.database_url is not None:
            return make_url(self.database_url.get_secret_value()).set(drivername=DRIVER)
        password = self.postgres_password
        return URL.create(
            DRIVER,
            username=self.postgres_user,
            password=password.get_secret_value() if password else None,
            host=self.postgres_host,
            port=POSTGRES_PORT,
            database=self.postgres_db,
        )

    def sqlalchemy_app_url(self) -> URL:
        """URL of the application role; required by the API, not by Alembic."""
        if self.app_database_url is not None:
            url = make_url(self.app_database_url.get_secret_value()).set(drivername=DRIVER)
        else:
            password = self.app_postgres_password
            if not self.app_postgres_user or not password:
                raise ValueError(
                    "Missing APP_POSTGRES_USER or APP_POSTGRES_PASSWORD. Set APP_DATABASE_URL "
                    "or both variables (see .env.example)."
                )
            url = self.sqlalchemy_url().set(
                username=self.app_postgres_user, password=password.get_secret_value()
            )
        if url.username == self.sqlalchemy_url().username:
            raise ValueError("The application role must differ from the owner role.")
        return url


class AuthSettings(BaseSettings):
    """Separate from the database ones, so Alembic and the tests do not need the JWT secret."""

    model_config = COMMON

    jwt_secret: SecretStr = SecretStr("")

    @model_validator(mode="after")
    def _secret_is_long_enough(self) -> Self:
        if len(self.jwt_secret.get_secret_value()) < JWT_SECRET_MIN_LENGTH:
            raise ValueError(
                f"JWT_SECRET needs at least {JWT_SECRET_MIN_LENGTH} characters. "
                'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
        return self
