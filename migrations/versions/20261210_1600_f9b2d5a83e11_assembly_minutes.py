"""assembly minutes

Revision ID: f9b2d5a83e11
Revises: e8a1c4f79d20
Create Date: 2026-12-10 16:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. One new table.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f9b2d5a83e11"
down_revision: str | Sequence[str] | None = "e8a1c4f79d20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression


def upgrade() -> None:
    op.create_table(
        "minutes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("assembly_id", sa.Uuid(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("octet_length(content) > 0", name=op.f("ck_minutes_content_not_empty")),
        sa.CheckConstraint("char_length(sha256) = 64", name=op.f("ck_minutes_sha256_length")),
        sa.ForeignKeyConstraint(
            ["community_id", "assembly_id"],
            ["assemblies.assembly.community_id", "assemblies.assembly.id"],
            name="fk_minutes_community_id_assembly",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_minutes")),
        sa.UniqueConstraint("community_id", "assembly_id", name="uq_minutes_community_assembly"),
        schema="assemblies",
    )
    full = "assemblies.minutes"
    op.execute(f"ALTER TABLE {full} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {full} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {full} USING ({POLICY}) WITH CHECK ({POLICY})"
    )
    # Written once: never edited, never deleted.
    op.execute(
        """
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'assemblies' AND table_name = 'minutes'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE UPDATE, DELETE ON assemblies.minutes FROM %I',
                               grantee_role);
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    op.drop_table("minutes", schema="assemblies")
