"""Migrations go down and up again, and the models match what they create."""

from collections.abc import Callable
from decimal import Decimal
from uuid import uuid4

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
TOLERANCE_PARENT = "f3b8d1a7c924"  # before 1ecd88aaf503, which adds the coefficient tolerance
MAX_TENANTS_PARENT = "1ecd88aaf503"  # before 63509ec6057f, which adds max_tenants_per_unit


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


def test_downgrading_the_tolerance_refuses_while_its_audit_exists_and_deletes_nothing(
    owner_engine: Engine, alembic_config: Callable[[Connection], Config]
) -> None:
    """`rule_change` is append-only history: the downgrade never deletes from it."""
    community_id, change_id = uuid4(), uuid4()
    with owner_engine.connect() as connection, connection.begin() as transaction:
        connection.execute(
            text(
                "INSERT INTO communities.community (id, name, nit, city, address, created_at) "
                "VALUES (:id, 'Torres', '900123456-8', 'Bogotá', 'Calle 1', now())"
            ),
            {"id": community_id},
        )
        connection.execute(
            text(
                "INSERT INTO communities.rule_change (id, community_id, rule, previous_value, "
                "new_value, changed_by, changed_at) VALUES (:id, :community, "
                "'coefficient_tolerance', '0.050', '0.500', :by, now())"
            ),
            {"id": change_id, "community": community_id, "by": uuid4()},
        )
        with pytest.raises(RuntimeError, match="Cannot downgrade: 1 audit record"):
            command.downgrade(alembic_config(connection), TOLERANCE_PARENT)
        audited = connection.execute(
            text("SELECT count(*) FROM communities.rule_change WHERE id = :id"), {"id": change_id}
        ).scalar_one()
        has_column = connection.execute(
            text(
                "SELECT count(*) FROM information_schema.columns WHERE table_schema = "
                "'communities' AND table_name = 'community_rules' "
                "AND column_name = 'coefficient_tolerance'"
            )
        ).scalar_one()
        transaction.rollback()  # leave no community or audit row behind
    assert (audited, has_column) == (1, 1)


def test_downgrading_the_tolerance_refuses_while_a_community_totals_more_than_100(
    owner_engine: Engine, alembic_config: Callable[[Connection], Config]
) -> None:
    """A load may use the default tolerance without any audit record; the previous code caps
    the total at 100 %, so the downgrade leaves that to the operator and adjusts nothing."""
    community_id = uuid4()
    with owner_engine.connect() as connection, connection.begin() as transaction:
        connection.execute(
            text(
                "INSERT INTO communities.community (id, name, nit, city, address, created_at) "
                "VALUES (:id, 'Torres', '900123456-8', 'Bogotá', 'Calle 1', now())"
            ),
            {"id": community_id},
        )
        for number, coefficient in (("1", "60.000000"), ("2", "40.030000")):  # total 100.03
            connection.execute(
                text(
                    "INSERT INTO communities.unit (id, community_id, tower, number, "
                    "coefficient, created_at) VALUES (:id, :community, 'A', :number, "
                    ":coefficient, now())"
                ),
                {
                    "id": uuid4(),
                    "community": community_id,
                    "number": number,
                    "coefficient": coefficient,
                },
            )
        with pytest.raises(RuntimeError, match="Cannot downgrade: 1 community"):
            command.downgrade(alembic_config(connection), TOLERANCE_PARENT)
        stored = connection.execute(
            text("SELECT sum(coefficient) FROM communities.unit WHERE community_id = :id"),
            {"id": community_id},
        ).scalar_one()
        transaction.rollback()  # leave no community or unit behind
    assert stored == Decimal("100.030000")  # nothing was adjusted


def test_downgrading_the_tolerance_without_audit_goes_back_and_forward(
    owner_engine: Engine, alembic_config: Callable[[Connection], Config]
) -> None:
    with owner_engine.begin() as connection:
        command.downgrade(alembic_config(connection), TOLERANCE_PARENT)
        command.upgrade(alembic_config(connection), "head")


def test_downgrading_max_tenants_refuses_while_its_audit_exists_and_deletes_nothing(
    owner_engine: Engine, alembic_config: Callable[[Connection], Config]
) -> None:
    community_id, change_id = uuid4(), uuid4()
    with owner_engine.connect() as connection, connection.begin() as transaction:
        connection.execute(
            text(
                "INSERT INTO communities.community (id, name, nit, city, address, created_at) "
                "VALUES (:id, 'Torres', '900123456-8', 'Bogotá', 'Calle 1', now())"
            ),
            {"id": community_id},
        )
        connection.execute(
            text(
                "INSERT INTO communities.rule_change (id, community_id, rule, previous_value, "
                "new_value, changed_by, changed_at) VALUES (:id, :community, "
                "'max_tenants_per_unit', '2', '3', :by, now())"
            ),
            {"id": change_id, "community": community_id, "by": uuid4()},
        )
        with pytest.raises(RuntimeError, match="Cannot downgrade: 1 audit record"):
            command.downgrade(alembic_config(connection), MAX_TENANTS_PARENT)
        audited = connection.execute(
            text("SELECT count(*) FROM communities.rule_change WHERE id = :id"), {"id": change_id}
        ).scalar_one()
        transaction.rollback()  # leave no community or audit row behind
    assert audited == 1


def test_downgrading_max_tenants_without_audit_goes_back_and_forward(
    owner_engine: Engine, alembic_config: Callable[[Connection], Config]
) -> None:
    with owner_engine.begin() as connection:
        command.downgrade(alembic_config(connection), MAX_TENANTS_PARENT)
        command.upgrade(alembic_config(connection), "head")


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
