"""residents: remember which ended tenancies were announced

Revision ID: e2a7b4c91d36
Revises: c4d8a1f03e57
Create Date: 2026-12-08 10:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md): the column is
nullable, so code that does not know it keeps inserting and updating. Tenancies and household
that ended before this migration are marked announced at their end: nothing reacts to
`TenancyEnded` yet, and announcing old history on the first run would be noise. The 90-day
notice is not backfilled: a tenancy inside its 90 days is noticed on the first run, which is
what the owners and the tenant were owed.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e2a7b4c91d36"
down_revision: str | Sequence[str] | None = "c4d8a1f03e57"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "person_unit",
        sa.Column("ended_published_at", sa.DateTime(timezone=True), nullable=True),
        schema="residents",
    )
    op.add_column(
        "person_unit",
        sa.Column("renewal_notice_for", sa.DateTime(timezone=True), nullable=True),
        schema="residents",
    )
    # The table forces row-level security, which hides every row from a context-less owner:
    # lift `FORCE` for the backfill and restore it, all in this transaction (DDL is
    # transactional, and the table is locked until it ends).
    op.execute("ALTER TABLE residents.person_unit NO FORCE ROW LEVEL SECURITY")
    op.execute(
        "UPDATE residents.person_unit SET ended_published_at = valid_until "
        "WHERE valid_until IS NOT NULL AND valid_until <= now() "
        "AND kind IN ('tenant', 'household')"
    )
    op.execute("ALTER TABLE residents.person_unit FORCE ROW LEVEL SECURITY")
    op.create_index(
        "ix_person_unit_unannounced_end",
        "person_unit",
        ["community_id", "valid_until"],
        schema="residents",
        postgresql_where=sa.text(
            "ended_published_at IS NULL AND valid_until IS NOT NULL "
            "AND kind IN ('tenant', 'household')"
        ),
    )


def downgrade() -> None:
    op.drop_index("ix_person_unit_unannounced_end", table_name="person_unit", schema="residents")
    op.drop_column("person_unit", "renewal_notice_for", schema="residents")
    op.drop_column("person_unit", "ended_published_at", schema="residents")
