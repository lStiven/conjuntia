"""an invitation records the community that sent it

Revision ID: c4d8a1f03e57
Revises: 7b1c0e5a9d42
Create Date: 2026-12-07 21:30:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md): the column is
nullable (NULL is the platform), so code that does not know it keeps inserting. It is not named
`community_id` on purpose: `identity.invitation` is global and has no row-level security.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4d8a1f03e57"
down_revision: str | Sequence[str] | None = "7b1c0e5a9d42"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "invitation", sa.Column("origin_community", sa.Uuid(), nullable=True), schema="identity"
    )


def downgrade() -> None:
    op.drop_column("invitation", "origin_community", schema="identity")
