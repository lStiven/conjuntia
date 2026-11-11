"""Migrations go down and up again, and the models match what they create."""

from collections.abc import Callable

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Connection, Engine

from mi_conjunto.database import METADATA


def test_downgrade_to_base_and_back_to_head(
    engine: Engine, alembic_config: Callable[[Connection], Config]
) -> None:
    with engine.begin() as connection:
        command.downgrade(alembic_config(connection), "base")
        command.upgrade(alembic_config(connection), "head")


def test_models_and_migrations_agree(engine: Engine) -> None:
    """A model changed without its migration would show up here as a difference."""
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection, opts={"include_schemas": True, "compare_type": True}
        )
        assert compare_metadata(context, list(METADATA)) == []
