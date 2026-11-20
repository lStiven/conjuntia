"""create communities.unit with row-level security

Revision ID: a7c3e91b5d20
Revises: 1dafb15cc402
Create Date: 2026-11-20 10:00:00.000000

First table with `community_id`. No GRANTs: the default privileges of
scripts/app-role-grants.sql give the application role DML on new tables.

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7c3e91b5d20"
down_revision: str | Sequence[str] | None = "1dafb15cc402"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "communities"
CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "unit",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("tower", sa.String(length=50), nullable=False),
        sa.Column("number", sa.String(length=50), nullable=False),
        sa.Column("coefficient", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("tower = btrim(tower)", name=op.f("ck_unit_tower_trimmed")),
        sa.CheckConstraint(
            "number = btrim(number) AND number <> ''", name=op.f("ck_unit_number_not_blank")
        ),
        sa.CheckConstraint(
            "coefficient > 0 AND coefficient <= 100", name=op.f("ck_unit_coefficient_range")
        ),
        sa.ForeignKeyConstraint(
            ["community_id"],
            [f"{SCHEMA}.community.id"],
            name=op.f("fk_unit_community_id_community"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_unit")),
        sa.UniqueConstraint(
            "community_id", "tower", "number", name=op.f("uq_unit_community_tower_number")
        ),
        sa.UniqueConstraint("community_id", "id", name=op.f("uq_unit_community_id_id")),
        schema=SCHEMA,
    )
    op.execute(f"ALTER TABLE {SCHEMA}.unit ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {SCHEMA}.unit FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {SCHEMA}.unit "
        f"USING (community_id = {CONTEXT}) WITH CHECK (community_id = {CONTEXT})"
    )


def downgrade() -> None:
    op.drop_table("unit", schema=SCHEMA)
