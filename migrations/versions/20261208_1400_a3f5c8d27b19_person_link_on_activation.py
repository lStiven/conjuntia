"""residents: only a person staff vouched for is linked when their address activates

Revision ID: a3f5c8d27b19
Revises: d074f08b4435
Create Date: 2026-12-08 14:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md): the column is
`NOT NULL DEFAULT false`, so code that does not know it keeps inserting. Persons already waiting
for an address are not backfilled: they stay waiting until `units.manage` completes the link
(`POST .../people/{id}/invitation`), which is the point of the change; nothing is in production.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a3f5c8d27b19"
down_revision: str | Sequence[str] | None = "d074f08b4435"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "person",
        sa.Column("link_on_activation", sa.Boolean(), server_default=sa.false(), nullable=False),
        schema="residents",
    )


def downgrade() -> None:
    op.drop_column("person", "link_on_activation", schema="residents")
