"""assembly proxy

Revision ID: c6e9a2d57fb8
Revises: b5d8f1c46ea7
Create Date: 2026-12-10 13:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. One new table.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c6e9a2d57fb8"
down_revision: str | Sequence[str] | None = "b5d8f1c46ea7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression


def upgrade() -> None:
    op.create_table(
        "proxy",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("assembly_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("grantor_person", sa.Uuid(), nullable=False),
        sa.Column("grantee_person", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("granted_by", sa.Uuid(), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "status IN ('granted', 'revoked', 'void')", name=op.f("ck_proxy_status_known")
        ),
        sa.CheckConstraint(
            "grantor_person <> grantee_person", name=op.f("ck_proxy_not_to_oneself")
        ),
        sa.CheckConstraint(
            "(status = 'granted') = (ended_at IS NULL)",
            name=op.f("ck_proxy_ended_when_not_granted"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "assembly_id"],
            ["assemblies.assembly.community_id", "assemblies.assembly.id"],
            name="fk_proxy_community_id_assembly",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_proxy")),
        sa.UniqueConstraint("community_id", "id", name="uq_proxy_community_id_id"),
        schema="assemblies",
    )
    op.create_index(
        "uq_proxy_granted_unit",
        "proxy",
        ["community_id", "assembly_id", "unit_id"],
        unique=True,
        schema="assemblies",
        postgresql_where=sa.text("status = 'granted'"),
    )
    op.create_index(
        "ix_proxy_granted_grantee",
        "proxy",
        ["community_id", "assembly_id", "grantee_person"],
        schema="assemblies",
        postgresql_where=sa.text("status = 'granted'"),
    )
    op.create_index(
        "ix_proxy_granted_grantor",
        "proxy",
        ["community_id", "grantor_person", "unit_id"],
        schema="assemblies",
        postgresql_where=sa.text("status = 'granted'"),
    )
    full = "assemblies.proxy"
    op.execute(f"ALTER TABLE {full} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {full} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {full} USING ({POLICY}) WITH CHECK ({POLICY})"
    )
    # Never deleted; only the columns that end a proxy may be updated.
    op.execute(
        """
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'assemblies' AND table_name = 'proxy'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE UPDATE, DELETE ON assemblies.proxy FROM %I',
                               grantee_role);
                EXECUTE format(
                    'GRANT UPDATE (status, ended_at, ended_by) ON assemblies.proxy TO %I',
                    grantee_role);
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    op.drop_table("proxy", schema="assemblies")
