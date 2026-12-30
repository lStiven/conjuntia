"""assembly proxy code

Revision ID: d4a8c1e7f360
Revises: c3f6b9e4d722
Create Date: 2026-12-29 10:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. One new table,
which an older version never reads.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4a8c1e7f360"
down_revision: str | Sequence[str] | None = "c3f6b9e4d722"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression


def upgrade() -> None:
    op.create_table(
        "proxy_code",
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=8), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("community_id", "person_id", name=op.f("pk_proxy_code")),
        sa.UniqueConstraint("community_id", "code", name=op.f("uq_proxy_code_community_id_code")),
        schema="assemblies",
    )
    full = "assemblies.proxy_code"
    op.execute(f"ALTER TABLE {full} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {full} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {full} USING ({POLICY}) WITH CHECK ({POLICY})"
    )
    # Never deleted; changing the code updates it and its instant, never whose it is.
    op.execute(
        """
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'assemblies' AND table_name = 'proxy_code'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE UPDATE, DELETE ON assemblies.proxy_code FROM %I',
                               grantee_role);
                EXECUTE format('GRANT UPDATE (code, created_at) ON assemblies.proxy_code TO %I',
                               grantee_role);
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    op.drop_table("proxy_code", schema="assemblies")
