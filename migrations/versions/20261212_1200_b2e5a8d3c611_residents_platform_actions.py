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
    """Never erases history: refuses while a row records a platform action, as the other
    `by_platform` migration does (re-upgrading would default those rows to `false` and show a
    local name for a platform action)."""
    connection = op.get_bind()
    # Both tables force row-level security, which hides every row from a context-less owner
    # that cannot bypass it: `off` makes such an owner fail loudly instead of counting zero.
    connection.execute(sa.text("SET LOCAL row_security = off"))
    # Both locked before either is counted, until the end of this transaction, which also drops
    # the columns: a writer of a marked row either committed before the count or fails after.
    for table in ("role_assignment", "role_change"):
        connection.execute(sa.text(f"LOCK TABLE residents.{table} IN SHARE ROW EXCLUSIVE MODE"))
    for table in ("role_assignment", "role_change"):
        marked = connection.execute(
            sa.text(f"SELECT count(*) FROM residents.{table} WHERE by_platform")
        ).scalar_one()
        if marked:
            raise RuntimeError(
                f"residents.{table} has {marked} rows made by the platform; "
                "dropping by_platform would erase that history"
            )
    for table in ("role_change", "role_assignment"):
        op.drop_column(table, "by_platform", schema="residents")
