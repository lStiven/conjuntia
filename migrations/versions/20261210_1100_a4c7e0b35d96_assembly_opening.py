"""assembly opening: what an assembly copies when it opens

Revision ID: a4c7e0b35d96
Revises: f3b6d9a24c85
Create Date: 2026-12-10 11:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. The new columns are nullable and a new
table is added, so the previous code, which writes neither, keeps working.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a4c7e0b35d96"
down_revision: str | Sequence[str] | None = "f3b6d9a24c85"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression


def upgrade() -> None:
    op.add_column(
        "assembly",
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        schema="assemblies",
    )
    op.add_column(
        "assembly",
        sa.Column("rules", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        schema="assemblies",
    )
    op.add_column(
        "assembly", sa.Column("units_confirmed", sa.Integer(), nullable=True), schema="assemblies"
    )
    op.add_column(
        "assembly",
        sa.Column("coefficient_total", sa.Numeric(precision=9, scale=6), nullable=True),
        schema="assemblies",
    )
    op.add_column(
        "assembly",
        sa.Column("attendance_seed", sa.LargeBinary(), nullable=True),
        schema="assemblies",
    )
    op.create_check_constraint(
        "ck_assembly_open_has_its_copy",
        "assembly",
        "status <> 'open' OR (opened_at IS NOT NULL AND rules IS NOT NULL "
        "AND units_confirmed IS NOT NULL AND coefficient_total IS NOT NULL "
        "AND attendance_seed IS NOT NULL)",
        schema="assemblies",
    )
    op.create_table(
        "assembly_unit",
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("assembly_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("coefficient", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("may_vote", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "coefficient > 0 AND coefficient <= 100",
            name=op.f("ck_assembly_unit_coefficient_range"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "assembly_id"],
            ["assemblies.assembly.community_id", "assemblies.assembly.id"],
            name="fk_assembly_unit_community_id_assembly",
        ),
        sa.PrimaryKeyConstraint(
            "community_id", "assembly_id", "unit_id", name=op.f("pk_assembly_unit")
        ),
        schema="assemblies",
    )
    full = "assemblies.assembly_unit"
    op.execute(f"ALTER TABLE {full} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {full} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {full} USING ({POLICY}) WITH CHECK ({POLICY})"
    )
    # The copy is written once and never changed or deleted.
    _revoke("assembly_unit", "UPDATE, DELETE", None)
    # An assembly is never deleted; only the columns of opening may be updated, so far.
    _revoke(
        "assembly",
        "UPDATE",
        "status, opened_at, rules, units_confirmed, coefficient_total, attendance_seed",
    )


def _revoke(table: str, revoked: str, give_back: str | None) -> None:
    back = (
        f"EXECUTE format('GRANT UPDATE ({give_back}) ON assemblies.{table} TO %I', grantee_role);"
        if give_back
        else ""
    )
    op.execute(
        f"""
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'assemblies' AND table_name = '{table}'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE {revoked} ON assemblies.{table} FROM %I', grantee_role);
                {back}
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    # Give back what the upgrade took: table-level UPDATE on `assembly` to whoever holds a
    # column grant on it, before the columns (and their grants) go.
    op.execute(
        """
        DO $restore$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_column_grants
                WHERE table_schema = 'assemblies' AND table_name = 'assembly'
                      AND privilege_type = 'UPDATE' AND grantee <> current_user
            LOOP
                EXECUTE format('GRANT UPDATE ON assemblies.assembly TO %I', grantee_role);
            END LOOP;
        END
        $restore$
        """
    )
    op.drop_table("assembly_unit", schema="assemblies")
    op.drop_constraint("ck_assembly_open_has_its_copy", "assembly", schema="assemblies")
    op.drop_column("assembly", "attendance_seed", schema="assemblies")
    op.drop_column("assembly", "coefficient_total", schema="assemblies")
    op.drop_column("assembly", "units_confirmed", schema="assemblies")
    op.drop_column("assembly", "rules", schema="assemblies")
    op.drop_column("assembly", "opened_at", schema="assemblies")
