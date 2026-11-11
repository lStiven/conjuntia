"""create identity tables

Revision ID: 1dafb15cc402
Revises: cc29f4a009c2
Create Date: 2026-11-11 19:02:04.885572

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "1dafb15cc402"
down_revision: str | Sequence[str] | None = "cc29f4a009c2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "identity"


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema(SCHEMA, if_not_exists=True))
    op.create_table(
        "account",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "full_name = btrim(full_name) AND full_name <> ''",
            name=op.f("ck_account_name_not_blank"),
        ),
        sa.CheckConstraint("email = lower(btrim(email))", name=op.f("ck_account_email_normalized")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_account")),
        sa.UniqueConstraint("email", name=op.f("uq_account_email")),
        schema=SCHEMA,
    )
    op.create_table(
        "login_attempt",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("ip", sa.String(length=45), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_login_attempt")),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_login_attempt_email_attempted_at",
        "login_attempt",
        ["email", "attempted_at"],
        unique=False,
        schema=SCHEMA,
    )
    op.create_index(
        "ix_login_attempt_ip_attempted_at",
        "login_attempt",
        ["ip", "attempted_at"],
        unique=False,
        schema=SCHEMA,
    )
    op.create_table(
        "platform_administrator",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "valid_until IS NULL OR valid_until > valid_from",
            name=op.f("ck_platform_administrator_valid_period"),
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["identity.account.id"],
            name=op.f("fk_platform_administrator_account_id_account"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platform_administrator")),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_platform_administrator_open_grant",
        "platform_administrator",
        ["account_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("valid_until IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_platform_administrator_open_grant",
        table_name="platform_administrator",
        schema=SCHEMA,
        postgresql_where=sa.text("valid_until IS NULL"),
    )
    op.drop_table("platform_administrator", schema=SCHEMA)
    op.drop_index("ix_login_attempt_ip_attempted_at", table_name="login_attempt", schema=SCHEMA)
    op.drop_index("ix_login_attempt_email_attempted_at", table_name="login_attempt", schema=SCHEMA)
    op.drop_table("login_attempt", schema=SCHEMA)
    op.drop_table("account", schema=SCHEMA)
    op.execute(sa.schema.DropSchema(SCHEMA))
