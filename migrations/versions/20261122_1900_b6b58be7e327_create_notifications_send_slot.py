"""create notifications.send_slot, each provider's next free send slot

Revision ID: b6b58be7e327
Revises: d6fa4b83e159
Create Date: 2026-11-22 19:00:00.000000

A global table (one row per provider, like the provider's own limit), so it carries no
`community_id` and no row-level security (approved 2026-11-22). The application role gets
DML through the default privileges of scripts/app-role-grants.sql; the job worker role gets
nothing.

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b6b58be7e327"
down_revision: str | Sequence[str] | None = "d6fa4b83e159"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "notifications"


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema(SCHEMA, if_not_exists=True))
    op.create_table(
        "send_slot",
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("next_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "provider = btrim(provider) AND provider <> ''",
            name=op.f("ck_send_slot_provider_not_blank"),
        ),
        sa.PrimaryKeyConstraint("provider", name=op.f("pk_send_slot")),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("send_slot", schema=SCHEMA)
    op.execute(sa.schema.DropSchema(SCHEMA))
