"""Application settings, read and validated once from the environment.

Real environment variables win over the repository's `.env`, which only exists in
development. Only the composition root (main.py, database.py, Alembic) builds
Settings; modules never read the environment and receive what they need.
Credentials are `SecretStr`, so printing or logging the settings never shows them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, make_url

ENV_FILE: Final = Path(__file__).resolve().parents[2] / ".env"
DRIVER: Final = "postgresql+psycopg"
POSTGRES_PORT: Final = 5432
JWT_SECRET_MIN_LENGTH: Final = 32
JOB_RUNNER_SECRET_MIN_LENGTH: Final = 32
INVITATION_SECRET_MIN_LENGTH: Final = 32
GATEHOUSE_SECRET_MIN_LENGTH: Final = 32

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


class SessionSettings(BaseSettings):
    """The refresh cookie and the web app's origin (approved 2026-11-23).

    `WEB_BASE_URL` is the only origin allowed to refresh or close a session (CSRF check) and the
    base of the links sent by email. It has no default (approved 2026-11-23): the app refuses
    to start without it, so a forgotten value never reaches a user. The cookie path is the one
    the browser sees, behind the web app's `/api` proxy. The cookie is always `Secure`.
    """

    model_config = COMMON

    web_base_url: str = Field(pattern=r"^https?://[^/\s]+$")
    refresh_cookie_path: str = Field(default="/api/identity", pattern=r"^/\S*$")


class InvitationSettings(BaseSettings):
    """The key that signs an invitation's link (M7). Required: a default would sign every link
    with a key everyone knows. The link's base is `SessionSettings.web_base_url`."""

    model_config = COMMON

    # Rotating it invalidates the open invitations.
    invitation_secret: SecretStr = SecretStr("")

    @model_validator(mode="after")
    def _is_long_enough(self) -> Self:
        if len(self.invitation_secret.get_secret_value()) < INVITATION_SECRET_MIN_LENGTH:
            raise ValueError(
                f"INVITATION_SECRET needs at least {INVITATION_SECRET_MIN_LENGTH} characters. "
                'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
        return self


class GatehouseSettings(BaseSettings):
    """The key behind visitor QR tokens, the address hashes and the document index (M10).
    Required: a default would sign every code with a key everyone knows. Rotating it voids
    the codes already issued."""

    model_config = COMMON

    gatehouse_secret: SecretStr = SecretStr("")

    @model_validator(mode="after")
    def _is_long_enough(self) -> Self:
        if len(self.gatehouse_secret.get_secret_value()) < GATEHOUSE_SECRET_MIN_LENGTH:
            raise ValueError(
                f"GATEHOUSE_SECRET needs at least {GATEHOUSE_SECRET_MIN_LENGTH} characters. "
                'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
        return self


class RequestLimitSettings(BaseSettings):
    """How much body a request may carry and how long it may take to arrive (M8.4, approved
    2026-12-04). Defaults are the approved values."""

    model_config = COMMON

    json_body_max_bytes: int = Field(default=1_048_576, ge=1)
    units_csv_max_bytes: int = Field(default=2_097_152, ge=1)
    units_csv_max_rows: int = Field(default=5_000, ge=1)
    body_read_timeout_seconds: float = Field(default=30, gt=0)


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
    # The gatehouse log (M10.3) lives in the same DynamoDB, in its own table.
    gate_log_table: str = Field(default="mi_conjunto_gate_log", min_length=3)
