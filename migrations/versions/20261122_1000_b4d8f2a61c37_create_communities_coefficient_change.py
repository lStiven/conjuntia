"""create communities.coefficient_change with row-level security

Revision ID: b4d8f2a61c37
Revises: a7c3e91b5d20
Create Date: 2026-11-22 10:00:00.000000

Append-only audit of coefficient changes. No GRANTs: the default privileges of
scripts/app-role-grants.sql give the application role DML on new tables. This
migration then revokes UPDATE and DELETE from every role but the owner, so the audit
cannot be rewritten or deleted (approved 2026-11-22); the grants script repeats the
revoke, so running it again on an existing database does not restore them.

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b4d8f2a61c37"
down_revision: str | Sequence[str] | None = "a7c3e91b5d20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "communities"
CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "coefficient_change",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("previous_coefficient", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("new_coefficient", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "previous_coefficient > 0 AND previous_coefficient <= 100",
            name=op.f("ck_coefficient_change_previous_coefficient_range"),
        ),
        sa.CheckConstraint(
            "new_coefficient > 0 AND new_coefficient <= 100",
            name=op.f("ck_coefficient_change_new_coefficient_range"),
        ),
        sa.CheckConstraint(
            "previous_coefficient <> new_coefficient",
            name=op.f("ck_coefficient_change_coefficient_changed"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id"],
            [f"{SCHEMA}.community.id"],
            name=op.f("fk_coefficient_change_community_id_community"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "unit_id"],
            [f"{SCHEMA}.unit.community_id", f"{SCHEMA}.unit.id"],
            name=op.f("fk_coefficient_change_community_id_unit"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coefficient_change")),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_coefficient_change_community_id_unit_id",
        "coefficient_change",
        ["community_id", "unit_id"],
        unique=False,
        schema=SCHEMA,
    )
    op.execute(f"ALTER TABLE {SCHEMA}.coefficient_change ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {SCHEMA}.coefficient_change FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {SCHEMA}.coefficient_change "
        f"USING (community_id = {CONTEXT}) WITH CHECK (community_id = {CONTEXT})"
    )
    # No role name is known here, so revoke from every grantee except the table's owner.
    op.execute(
        f"""
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = '{SCHEMA}' AND table_name = 'coefficient_change'
                      AND privilege_type IN ('UPDATE', 'DELETE') AND grantee <> current_user
            LOOP
                EXECUTE format(
                    'REVOKE UPDATE, DELETE ON {SCHEMA}.coefficient_change FROM %I', grantee_role
                );
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    op.drop_index(
        "ix_coefficient_change_community_id_unit_id",
        table_name="coefficient_change",
        schema=SCHEMA,
    )
    op.drop_table("coefficient_change", schema=SCHEMA)
