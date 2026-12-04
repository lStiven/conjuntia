"""Migrations go down and up again, and the models match what they create."""

from collections.abc import Callable

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Connection, Engine, text

from mi_conjunto.database import METADATA
from mi_conjunto.identity.api import PURGE_LOGIN_ATTEMPTS, PURGE_REFRESH_TOKENS


def test_downgrade_to_base_and_back_to_head(
    owner_engine: Engine, alembic_config: Callable[[Connection], Config]
) -> None:
    with owner_engine.begin() as connection:
        command.downgrade(alembic_config(connection), "base")
        command.upgrade(alembic_config(connection), "head")


@pytest.mark.parametrize("kind", [PURGE_LOGIN_ATTEMPTS, PURGE_REFRESH_TOKENS])
def test_the_migrations_queue_exactly_one_global_clean_up_of_each_kind(
    owner_engine: Engine, alembic_config: Callable[[Connection], Config], kind: str
) -> None:
    pending = text(
        "SELECT count(*) FROM shared.job WHERE kind = :kind AND status = 'pending' "
        "AND community_id IS NULL"
    )
    with owner_engine.begin() as connection:
        command.downgrade(alembic_config(connection), "base")
        command.upgrade(alembic_config(connection), "head")
        first = connection.execute(pending, {"kind": kind}).scalar_one()
        command.downgrade(alembic_config(connection), "base")
        command.upgrade(alembic_config(connection), "head")
        again = connection.execute(pending, {"kind": kind}).scalar_one()
    assert (first, again) == (1, 1)


def test_models_and_migrations_agree(owner_engine: Engine) -> None:
    with owner_engine.connect() as connection:
        context = MigrationContext.configure(
            connection, opts={"include_schemas": True, "compare_type": True}
        )
        assert compare_metadata(context, list(METADATA)) == []
