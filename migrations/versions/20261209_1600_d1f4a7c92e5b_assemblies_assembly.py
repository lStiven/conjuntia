"""assemblies assembly

Revision ID: d1f4a7c92e5b
Revises: c4e7a9d1f2b3
Create Date: 2026-12-09 16:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. A new schema with one new table.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d1f4a7c92e5b"
down_revision: str | Sequence[str] | None = "c4e7a9d1f2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema("assemblies", if_not_exists=True))
    op.create_table(
        "assembly",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=150), nullable=False),
        sa.Column("location", sa.String(length=200), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("convened_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notice_queued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("whatsapp_text", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "title = btrim(title) AND char_length(title) BETWEEN 1 AND 150",
            name=op.f("ck_assembly_title_clean"),
        ),
        sa.CheckConstraint(
            "location IS NULL OR (location = btrim(location) "
            "AND char_length(location) BETWEEN 1 AND 200)",
            name=op.f("ck_assembly_location_clean"),
        ),
        sa.CheckConstraint(
            "status IN ('convened', 'open', 'closed', 'cancelled')",
            name=op.f("ck_assembly_status_known"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assembly")),
        sa.UniqueConstraint("community_id", "id", name="uq_assembly_community_id_id"),
        schema="assemblies",
    )
    op.create_index(
        "ix_assembly_community_id_scheduled_at",
        "assembly",
        ["community_id", "scheduled_at"],
        schema="assemblies",
    )
    full = "assemblies.assembly"
    op.execute(f"ALTER TABLE {full} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {full} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {full} USING ({POLICY}) WITH CHECK ({POLICY})"
    )
    # An assembly is never deleted: a cancelled one keeps its row.
    op.execute(
        """
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'assemblies' AND table_name = 'assembly'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE DELETE ON assemblies.assembly FROM %I', grantee_role);
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    op.drop_table("assembly", schema="assemblies")
    op.execute(sa.schema.DropSchema("assemblies", if_exists=True))
