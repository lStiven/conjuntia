"""assembly proxy code used once

Revision ID: e5b9d2f8a471
Revises: d4a8c1e7f360
Create Date: 2026-12-30 10:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. One nullable column.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5b9d2f8a471"
down_revision: str | Sequence[str] | None = "d4a8c1e7f360"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "proxy_code",
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        schema="assemblies",
    )
    op.execute(
        """
        DO $grant$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'assemblies' AND table_name = 'proxy_code'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('GRANT UPDATE (used_at) ON assemblies.proxy_code TO %I',
                               grantee_role);
            END LOOP;
        END
        $grant$
        """
    )


def downgrade() -> None:
    op.drop_column("proxy_code", "used_at", schema="assemblies")
