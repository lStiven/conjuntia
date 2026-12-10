"""assembly attendance

Revision ID: b5d8f1c46ea7
Revises: a4c7e0b35d96
Create Date: 2026-12-10 12:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. One new table.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b5d8f1c46ea7"
down_revision: str | Sequence[str] | None = "a4c7e0b35d96"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression


def upgrade() -> None:
    op.create_table(
        "attendance",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("assembly_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=True),
        sa.Column("representing_person_id", sa.Uuid(), nullable=True),
        sa.Column("registered_by", sa.Uuid(), nullable=False),
        sa.Column("arrived_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("method IN ('qr', 'manual')", name=op.f("ck_attendance_method_known")),
        sa.CheckConstraint(
            "(method = 'qr') = (person_id IS NOT NULL)", name=op.f("ck_attendance_qr_has_a_person")
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "assembly_id"],
            ["assemblies.assembly.community_id", "assemblies.assembly.id"],
            name="fk_attendance_community_id_assembly",
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "assembly_id", "unit_id"],
            [
                "assemblies.assembly_unit.community_id",
                "assemblies.assembly_unit.assembly_id",
                "assemblies.assembly_unit.unit_id",
            ],
            name="fk_attendance_community_id_assembly_unit",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_attendance")),
        sa.UniqueConstraint(
            "community_id", "assembly_id", "unit_id", name="uq_attendance_community_assembly_unit"
        ),
        sa.UniqueConstraint("community_id", "id", name="uq_attendance_community_id_id"),
        schema="assemblies",
    )
    full = "assemblies.attendance"
    op.execute(f"ALTER TABLE {full} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {full} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {full} USING ({POLICY}) WITH CHECK ({POLICY})"
    )
    # Never edited, never deleted.
    op.execute(
        """
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'assemblies' AND table_name = 'attendance'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE UPDATE, DELETE ON assemblies.attendance FROM %I',
                               grantee_role);
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    op.drop_table("attendance", schema="assemblies")
