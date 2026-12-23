"""Checks that `.env` has what the local environment needs, without serving the API.

Usage: just check-env

It lists every problem at once: each group of settings is built on its own, so one missing
variable never hides the next, and a new class in `settings.py` is checked without touching this
script. Only when they are all fine does the API's own startup run, which holds the rules between
variables (that the secrets and the database roles differ). It never prints a value, only what is
wrong.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Final, Self

from pydantic import ValidationError, model_validator
from pydantic_settings import BaseSettings

from mi_conjunto import settings
from mi_conjunto.main import create_app

# What each database role needs, unless its URL is given whole.
DATABASE_ROLES: Final = {
    "database_url": ("postgres_user", "postgres_password", "postgres_db"),
    "app_database_url": ("app_postgres_user", "app_postgres_password"),
    "worker_database_url": ("worker_postgres_user", "worker_postgres_password"),
}
# Optional for the API (real AWS), needed by the scripts that create DynamoDB Local's tables.
LOCAL_DYNAMODB: Final = ("dynamodb_endpoint_url", "aws_access_key_id", "aws_secret_access_key")


class AnyDatabaseSettings(settings.DatabaseSettings):
    """The database variables as they are, so the three roles are reported together (the real
    class stops at the owner's)."""

    @model_validator(mode="after")
    def _database_is_defined(self) -> Self:
        return self


def load[S: BaseSettings](group: type[S], env_file: Path | None) -> S:
    # Pyright drops `_env_file` from a subclass's `__init__`; through `BaseSettings` it is accepted.
    return group(_env_file=env_file)


def without_value(group: BaseSettings, names: tuple[str, ...]) -> list[str]:
    return [
        f"{name.upper()} is missing (see .env.example)"
        for name in names
        if not getattr(group, name)
    ]


def database_problems(env_file: Path | None) -> list[str]:
    database = load(AnyDatabaseSettings, env_file)
    return [
        problem
        for url, names in DATABASE_ROLES.items()
        if getattr(database, url) is None
        for problem in without_value(database, names)
    ]


def describe(error: ValueError) -> list[str]:
    if not isinstance(error, ValidationError):
        return [str(error)]
    return [
        " ".join(
            [
                *(str(part).upper() for part in detail["loc"]),
                detail["msg"].removeprefix("Value error, "),
            ]
        )
        for detail in error.errors(include_input=False, include_context=False)
    ]


def group_problems(group: type[BaseSettings], env_file: Path | None) -> list[str]:
    try:
        if group is settings.DatabaseSettings:
            return database_problems(env_file)
        loaded = load(group, env_file)
    except ValueError as error:
        return describe(error)
    return without_value(loaded, LOCAL_DYNAMODB) if group is settings.NotificationSettings else []


def settings_problems(env_file: Path | None = settings.ENV_FILE) -> list[str]:
    """Everything missing or invalid, in the order of `settings.py`."""
    groups = [
        value
        for value in vars(settings).values()
        if isinstance(value, type) and issubclass(value, BaseSettings) and value is not BaseSettings
    ]
    return [problem for group in groups for problem in group_problems(group, env_file)]


async def start_and_stop() -> None:
    app = create_app()
    async with app.router.lifespan_context(app):
        pass


def startup_problems() -> list[str]:
    try:
        asyncio.run(start_and_stop())
    except ValueError as error:
        return describe(error)
    return []


def main() -> int:
    problems = settings_problems() or startup_problems()
    if problems:
        print("The local environment cannot start with this .env:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print(".env has what the local environment needs.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
