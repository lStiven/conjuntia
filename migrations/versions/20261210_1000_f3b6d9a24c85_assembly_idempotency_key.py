"""assembly idempotency key

Revision ID: f3b6d9a24c85
Revises: e2a5c8f13b74
Create Date: 2026-12-10 10:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. The column is nullable, so the
previous code, which does not write it, keeps working; the unique index ignores rows without it.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f3b6d9a24c85"
down_revision: str | Sequence[str] | None = "e2a5c8f13b74"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "assembly",
        sa.Column("idempotency_key", sa.String(length=64), nullable=True),
        schema="assemblies",
    )
    op.create_check_constraint(
        "ck_assembly_idempotency_key_length",
        "assembly",
        "idempotency_key IS NULL OR char_length(idempotency_key) BETWEEN 8 AND 64",
        schema="assemblies",
    )
    op.create_index(
        "uq_assembly_community_idempotency_key",
        "assembly",
        ["community_id", "idempotency_key"],
        unique=True,
        schema="assemblies",
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_assembly_community_idempotency_key", table_name="assembly", schema="assemblies"
    )
    op.drop_constraint("ck_assembly_idempotency_key_length", "assembly", schema="assemblies")
    op.drop_column("assembly", "idempotency_key", schema="assemblies")
