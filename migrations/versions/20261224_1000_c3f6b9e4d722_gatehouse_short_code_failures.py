"""gatehouse short code failures

Revision ID: c3f6b9e4d722
Revises: b2e5a8d3c611
Create Date: 2026-12-24 10:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. One new table, which an older version
never reads.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3f6b9e4d722"
down_revision: str | Sequence[str] | None = "b2e5a8d3c611"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression


def upgrade() -> None:
    op.create_table(
        "short_code_failure",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_short_code_failure")),
        schema="gatehouse",
    )
    op.create_index(
        "ix_short_code_failure_unit",
        "short_code_failure",
        ["community_id", "unit_id", "failed_at"],
        schema="gatehouse",
    )
    op.create_index(
        "ix_short_code_failure_account",
        "short_code_failure",
        ["community_id", "account_id", "failed_at"],
        schema="gatehouse",
    )
    full = "gatehouse.short_code_failure"
    op.execute(f"ALTER TABLE {full} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {full} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {full} USING ({POLICY}) WITH CHECK ({POLICY})"
    )
    # Insert-only for the application role.
    op.execute(
        """
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'gatehouse' AND table_name = 'short_code_failure'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE UPDATE, DELETE ON gatehouse.short_code_failure FROM %I',
                               grantee_role);
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    op.drop_table("short_code_failure", schema="gatehouse")
