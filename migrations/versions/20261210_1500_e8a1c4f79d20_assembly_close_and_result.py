"""assembly close and question result

Revision ID: e8a1c4f79d20
Revises: d7fab3e68c09
Create Date: 2026-12-10 15:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. Two nullable columns.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e8a1c4f79d20"
down_revision: str | Sequence[str] | None = "d7fab3e68c09"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The columns that move each table along (the previous migrations left them as column grants).
ASSEMBLY_COLUMNS = (
    "status, opened_at, rules, units_confirmed, coefficient_total, attendance_seed, closed_at"
)
QUESTION_COLUMNS = "status, opened_at, closed_at, quorum_coefficient, result"


def upgrade() -> None:
    op.add_column(
        "assembly",
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        schema="assemblies",
    )
    # A database downgraded and upgraded again may hold closed assemblies whose end was dropped.
    op.execute(
        "UPDATE assemblies.assembly SET closed_at = COALESCE(opened_at, now()) "
        "WHERE status = 'closed' AND closed_at IS NULL"
    )
    op.create_check_constraint(
        op.f("ck_assembly_closed_has_its_end"),
        "assembly",
        "status <> 'closed' OR closed_at IS NOT NULL",
        schema="assemblies",
    )
    op.add_column(
        "question",
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        schema="assemblies",
    )
    # Whoever may update the columns that move an assembly or a question along may now also
    # write the instant it closed and the official result, and nothing else.
    for table, columns in (("assembly", ASSEMBLY_COLUMNS), ("question", QUESTION_COLUMNS)):
        op.execute(
            f"""
            DO $grant$
            DECLARE
                grantee_role text;
            BEGIN
                FOR grantee_role IN
                    SELECT DISTINCT grantee FROM information_schema.role_column_grants
                    WHERE table_schema = 'assemblies' AND table_name = '{table}'
                          AND privilege_type = 'UPDATE' AND grantee <> current_user
                LOOP
                    EXECUTE format(
                        'GRANT UPDATE ({columns}) ON assemblies.{table} TO %I', grantee_role);
                END LOOP;
            END
            $grant$
            """
        )


def downgrade() -> None:
    op.drop_column("question", "result", schema="assemblies")
    op.drop_constraint("ck_assembly_closed_has_its_end", "assembly", schema="assemblies")
    op.drop_column("assembly", "closed_at", schema="assemblies")
