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

# The revision before each migration that queues a clean-up: downgrading to it removes that
# migration's seed, whatever migrations come later.
LOGIN_PURGE_SEED_PARENT = "e7a1c5d93f26"  # before c61211c6d142
REFRESH_PURGE_SEED_PARENT = "c61211c6d142"  # before f3b8d1a7c924


def test_downgrade_to_base_and_back_to_head(
    owner_engine: Engine, alembic_config: Callable[[Connection], Config]
) -> None:
    with owner_engine.begin() as connection:
        command.downgrade(alembic_config(connection), "base")
        command.upgrade(alembic_config(connection), "head")


def test_the_migrations_queue_exactly_one_login_attempt_clean_up(
    owner_engine: Engine, alembic_config: Callable[[Connection], Config]
) -> None:
    pending = text(
        "SELECT count(*) FROM shared.job WHERE kind = :kind AND status = 'pending' "
        "AND community_id IS NULL"
    )
    with owner_engine.begin() as connection:
        command.downgrade(alembic_config(connection), "base")
        command.upgrade(alembic_config(connection), "head")
        first = connection.execute(pending, {"kind": PURGE_LOGIN_ATTEMPTS}).scalar_one()
        command.downgrade(alembic_config(connection), LOGIN_PURGE_SEED_PARENT)
        command.upgrade(alembic_config(connection), "head")
        again = connection.execute(pending, {"kind": PURGE_LOGIN_ATTEMPTS}).scalar_one()
    assert (first, again) == (1, 1)


@pytest.mark.parametrize(
    ("kind", "revisions_back"),
    [
        (PURGE_LOGIN_ATTEMPTS, LOGIN_PURGE_SEED_PARENT),
        (PURGE_REFRESH_TOKENS, REFRESH_PURGE_SEED_PARENT),
    ],
)
def test_a_seeding_migration_does_not_queue_a_second_clean_up(
    owner_engine: Engine,
    alembic_config: Callable[[Connection], Config],
    kind: str,
    revisions_back: str,
) -> None:
    with owner_engine.begin() as connection:
        command.downgrade(alembic_config(connection), revisions_back)
        connection.execute(
            text(
                "INSERT INTO shared.job (id, community_id, kind, payload, status, attempts, "
                "run_after, created_at) VALUES (gen_random_uuid(), NULL, :kind, '{}'::jsonb, "
                "'pending', 0, now(), now())"
            ),
            {"kind": kind},
        )
        command.upgrade(alembic_config(connection), "head")
        count = connection.execute(
            text("SELECT count(*) FROM shared.job WHERE kind = :kind AND status = 'pending'"),
            {"kind": kind},
        ).scalar_one()
    assert count == 1


def test_models_and_migrations_agree(owner_engine: Engine) -> None:
    with owner_engine.connect() as connection:
        context = MigrationContext.configure(
            connection, opts={"include_schemas": True, "compare_type": True}
        )
        assert compare_metadata(context, list(METADATA)) == []


def test_the_migrations_queue_exactly_one_refresh_token_clean_up(
    owner_engine: Engine, alembic_config: Callable[[Connection], Config]
) -> None:
    pending = text(
        "SELECT count(*) FROM shared.job WHERE kind = :kind AND status = 'pending' "
        "AND community_id IS NULL"
    )
    with owner_engine.begin() as connection:
        command.downgrade(alembic_config(connection), "base")
        command.upgrade(alembic_config(connection), "head")
        first = connection.execute(pending, {"kind": PURGE_REFRESH_TOKENS}).scalar_one()
        command.downgrade(alembic_config(connection), REFRESH_PURGE_SEED_PARENT)
        command.upgrade(alembic_config(connection), "head")
        again = connection.execute(pending, {"kind": PURGE_REFRESH_TOKENS}).scalar_one()
    assert (first, again) == (1, 1)
