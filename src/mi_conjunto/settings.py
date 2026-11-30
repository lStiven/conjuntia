"""Application settings, read and validated once from the environment.

Real environment variables win over the repository's `.env`, which only exists in
development. Only the composition root (main.py, database.py, Alembic) builds
Settings; modules never read the environment and receive what they need.
Credentials are `SecretStr`, so printing or logging the settings never shows them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, make_url

ENV_FILE: Final = Path(__file__).resolve().parents[2] / ".env"
DRIVER: Final = "postgresql+psycopg"
POSTGRES_PORT: Final = 5432
JWT_SECRET_MIN_LENGTH: Final = 32
JOB_RUNNER_SECRET_MIN_LENGTH: Final = 32
INVITATION_SECRET_MIN_LENGTH: Final = 32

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
    # Job worker role (BYPASSRLS, but privileges on a few columns of shared.job only): it
    # claims due jobs of every community; the job itself runs as the application role.
    worker_database_url: SecretStr | None = None
    worker_postgres_user: str | None = None
    worker_postgres_password: SecretStr | None = None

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

    def sqlalchemy_worker_url(self) -> URL:
        """URL of the job worker role; required by the API's job runner, not by Alembic."""
        if self.worker_database_url is not None:
            url = make_url(self.worker_database_url.get_secret_value()).set(drivername=DRIVER)
        else:
            password = self.worker_postgres_password
            if not self.worker_postgres_user or not password:
                raise ValueError(
                    "Missing WORKER_POSTGRES_USER or WORKER_POSTGRES_PASSWORD. Set "
                    "WORKER_DATABASE_URL or both variables (see .env.example)."
                )
            url = self.sqlalchemy_url().set(
                username=self.worker_postgres_user, password=password.get_secret_value()
            )
        if url.username in (self.sqlalchemy_url().username, self.sqlalchemy_app_url().username):
            raise ValueError(
                "The job worker role must differ from the owner and application roles."
            )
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


class JobRunnerSettings(BaseSettings):
    """The secret the external cron sends to `POST /internal/jobs/run`; never a user's JWT."""

    model_config = COMMON

    job_runner_secret: SecretStr = SecretStr("")

    @model_validator(mode="after")
    def _secret_is_long_enough(self) -> Self:
        if len(self.job_runner_secret.get_secret_value()) < JOB_RUNNER_SECRET_MIN_LENGTH:
            raise ValueError(
                f"JOB_RUNNER_SECRET needs at least {JOB_RUNNER_SECRET_MIN_LENGTH} characters. "
                'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
        return self


class InvitationSettings(BaseSettings):
    """What the invitation link needs (M7). Both are required: a default would send links that
    point at the wrong place, or sign them with a key everyone knows."""

    model_config = COMMON

    # Signs the token in an invitation's link. Rotating it invalidates the open invitations.
    invitation_secret: SecretStr = SecretStr("")
    # Where the web app lives, without a path: the activation link is built on it, and it is
    # the only origin allowed to renew a session with the refresh cookie.
    web_base_url: str = ""

    @model_validator(mode="after")
    def _is_well_formed(self) -> Self:
        if len(self.invitation_secret.get_secret_value()) < INVITATION_SECRET_MIN_LENGTH:
            raise ValueError(
                f"INVITATION_SECRET needs at least {INVITATION_SECRET_MIN_LENGTH} characters. "
                'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
        parts = urlsplit(self.web_base_url)
        if parts.scheme not in {"http", "https"} or not parts.netloc or parts.path.strip("/"):
            raise ValueError(
                "WEB_BASE_URL is the web app's address without a path, e.g. https://app.example.com"
            )
        return self


class NotificationSettings(BaseSettings):
    """The email provider's per-second limit and where the delivery log lives (DynamoDB).

    The AWS credentials are read here, not by boto3 from the process environment, so the
    repository's env file works too. DynamoDB Local accepts any value.
    """

    model_config = COMMON

    email_per_second: int = Field(default=10, ge=1)
    dynamodb_endpoint_url: str | None = None  # DynamoDB Local in development and tests
    aws_region: str = "us-east-1"
    aws_access_key_id: SecretStr | None = None
    aws_secret_access_key: SecretStr | None = None
    delivery_log_table: str = Field(default="mi_conjunto_delivery_log", min_length=3)
