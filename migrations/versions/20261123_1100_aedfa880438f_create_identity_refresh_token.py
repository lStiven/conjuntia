"""create identity.refresh_token, the rotating tokens of a session

Revision ID: aedfa880438f
Revises: 5347a3767bdf
Create Date: 2026-11-23 11:00:00.000000

Approved 2026-11-23: one family of refresh tokens per login, rotated on every use; only each
token's SHA-256 hash is stored. Global like the account, so no `community_id` and no RLS. The
application role gets DML through the default privileges of scripts/app-role-grants.sql; the
job worker role gets nothing.

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "aedfa880438f"
down_revision: str | Sequence[str] | None = "5347a3767bdf"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "refresh_token",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("family_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "issued_at < expires_at AND expires_at <= family_expires_at",
            name=op.f("ck_refresh_token_valid_period"),
        ),
        sa.CheckConstraint(
            "octet_length(token_hash) = 32", name=op.f("ck_refresh_token_token_hash_is_sha256")
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["identity.account.id"],
            name=op.f("fk_refresh_token_account_id_account"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_token")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_token_token_hash")),
        schema="identity",
    )
    op.create_index(
        "ix_refresh_token_family_id",
        "refresh_token",
        ["family_id"],
        unique=False,
        schema="identity",
    )


def downgrade() -> None:
    op.drop_index("ix_refresh_token_family_id", table_name="refresh_token", schema="identity")
    op.drop_table("refresh_token", schema="identity")
