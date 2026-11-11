"""create communities.community

Revision ID: cc29f4a009c2
Revises:
Create Date: 2026-11-11 18:35:33.097999

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "cc29f4a009c2"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "communities"


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema(SCHEMA, if_not_exists=True))
    op.create_table(
        "community",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("nit", sa.String(length=20), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("address", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "name = btrim(name) AND name <> ''", name=op.f("ck_community_name_not_blank")
        ),
        sa.CheckConstraint(
            "city = btrim(city) AND city <> ''", name=op.f("ck_community_city_not_blank")
        ),
        sa.CheckConstraint(
            "address = btrim(address) AND address <> ''",
            name=op.f("ck_community_address_not_blank"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_community")),
        sa.UniqueConstraint("nit", name=op.f("uq_community_nit")),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("community", schema=SCHEMA)
    op.execute(sa.schema.DropSchema(SCHEMA))
