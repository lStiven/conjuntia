"""audit rows mark a platform administrator's changes

Revision ID: 7b1c0e5a9d42
Revises: 39ee64334046
Create Date: 2026-12-07 21:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md): the column has a
server default, so code that does not know it keeps inserting. The tables are append-only, so
the downgrade never deletes history: it refuses to run while a row records a platform change.

Every row that exists when this runs was written by a platform administrator: until M8.3 the
endpoints that audit these tables accepted no one else. So the column is added with `true` for
the existing rows (a metadata-only default, no `UPDATE` of an append-only table) and its default
is then set to `false` for the rows written from now on.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7b1c0e5a9d42"
down_revision: str | Sequence[str] | None = "39ee64334046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("coefficient_change", "rule_change")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(
            table,
            sa.Column("by_platform", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            schema="communities",
        )
        op.alter_column(table, "by_platform", server_default=sa.text("false"), schema="communities")


def downgrade() -> None:
    connection = op.get_bind()
    # The tables force row-level security, which hides every row from a context-less owner that
    # cannot bypass it. `off` makes such an owner fail loudly instead of counting zero.
    connection.execute(sa.text("SET LOCAL row_security = off"))
    # Held until the end of this transaction, which also drops the column: a writer of a marked
    # row either committed before the count or waits and fails once the column is gone.
    for table in TABLES:
        connection.execute(sa.text(f"LOCK TABLE communities.{table} IN SHARE ROW EXCLUSIVE MODE"))
    for table in TABLES:
        marked = connection.execute(
            sa.text(f"SELECT count(*) FROM communities.{table} WHERE by_platform")
        ).scalar_one()
        if marked:
            raise RuntimeError(
                f"communities.{table} has {marked} rows made by a platform administrator; "
                "dropping by_platform would erase that history"
            )
    for table in TABLES:
        op.drop_column(table, "by_platform", schema="communities")
