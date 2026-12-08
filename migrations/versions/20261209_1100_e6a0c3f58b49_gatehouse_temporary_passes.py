"""gatehouse temporary passes

Revision ID: e6a0c3f58b49
Revises: d5f9b2e47a38
Create Date: 2026-12-09 11:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. One new table, nothing else touched.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e6a0c3f58b49"
down_revision: str | Sequence[str] | None = "d5f9b2e47a38"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression


def upgrade() -> None:
    op.create_table(
        "temporary_pass",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("visitor_id", sa.Uuid(), nullable=False),
        sa.Column("issued_by", sa.Uuid(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("days", sa.SmallInteger(), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("void_reason", sa.String(length=100), nullable=True),
        sa.Column("issued_ip", sa.String(length=32), nullable=True),
        sa.CheckConstraint(
            "status IN ('active', 'void')", name=op.f("ck_temporary_pass_status_known")
        ),
        sa.CheckConstraint(
            "(status = 'void') = (voided_at IS NOT NULL)",
            name=op.f("ck_temporary_pass_void_has_instant"),
        ),
        sa.CheckConstraint(
            "valid_until > valid_from", name=op.f("ck_temporary_pass_window_not_empty")
        ),
        sa.CheckConstraint("days BETWEEN 1 AND 2", name=op.f("ck_temporary_pass_days_known")),
        sa.ForeignKeyConstraint(
            ["community_id", "visitor_id"],
            ["gatehouse.visitor.community_id", "gatehouse.visitor.id"],
            name="fk_temporary_pass_community_id_visitor",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_temporary_pass")),
        sa.UniqueConstraint("community_id", "id", name="uq_temporary_pass_community_id_id"),
        schema="gatehouse",
    )
    op.create_index(
        "ix_temporary_pass_community_id_unit_id",
        "temporary_pass",
        ["community_id", "unit_id", "valid_until"],
        schema="gatehouse",
    )
    op.create_index(
        "ix_temporary_pass_community_id_issued_by",
        "temporary_pass",
        ["community_id", "issued_by", "issued_at"],
        schema="gatehouse",
    )
    op.create_index(
        "ix_temporary_pass_community_id_issued_ip",
        "temporary_pass",
        ["community_id", "issued_ip", "issued_at"],
        schema="gatehouse",
    )
    full = "gatehouse.temporary_pass"
    op.execute(f"ALTER TABLE {full} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {full} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {full} USING ({POLICY}) WITH CHECK ({POLICY})"
    )
    # Never deleted; only voided: the application role updates three columns and nothing else.
    op.execute(
        """
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'gatehouse' AND table_name = 'temporary_pass'
                      AND grantee <> current_user
            LOOP
                EXECUTE format(
                    'REVOKE UPDATE, DELETE ON gatehouse.temporary_pass FROM %I', grantee_role);
                EXECUTE format(
                    'GRANT UPDATE (status, voided_at, void_reason) '
                    'ON gatehouse.temporary_pass TO %I', grantee_role);
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    op.drop_table("temporary_pass", schema="gatehouse")
