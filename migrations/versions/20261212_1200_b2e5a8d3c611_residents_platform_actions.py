"""residents: remember when the platform acted

Revision ID: b2e5a8d3c611
Revises: a1d4f7c92b50
Create Date: 2026-12-12 12:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md): two columns with
a default, which the previous code never writes. `role_assignment.by_platform` and
`role_change.by_platform` say the platform acted, so a name lookup of the account never shows a
local person for a platform action. Rows written before this keep `false`: the fact was not
recorded and cannot be reconstructed.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b2e5a8d3c611"
down_revision: str | Sequence[str] | None = "a1d4f7c92b50"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for table in ("role_assignment", "role_change"):
        op.add_column(
            table,
            sa.Column("by_platform", sa.Boolean(), server_default=sa.false(), nullable=False),
            schema="residents",
        )


def downgrade() -> None:
    for table in ("role_change", "role_assignment"):
        op.drop_column(table, "by_platform", schema="residents")
