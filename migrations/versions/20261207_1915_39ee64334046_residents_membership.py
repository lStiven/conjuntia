"""residents membership

Revision ID: 39ee64334046
Revises: 31fd864b9b2c
Create Date: 2026-12-07 19:15:37.979791

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "39ee64334046"
down_revision: str | Sequence[str] | None = "31fd864b9b2c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression
# The second approved exception (2026-12-04): an account reads its own memberships, in any
# community, before a community context exists. `SELECT` only.
BY_ACCOUNT = "account_id = NULLIF(current_setting('app.account_id', true), '')::uuid"


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_person_community_id_id_account_id",
        "person",
        ["community_id", "id", "account_id"],
        schema="residents",
    )
    op.create_table(
        "membership",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["community_id", "person_id", "account_id"],
            ["residents.person.community_id", "residents.person.id", "residents.person.account_id"],
            name="fk_membership_person",
        ),
        sa.PrimaryKeyConstraint("account_id", "community_id", name=op.f("pk_membership")),
        sa.UniqueConstraint("community_id", "person_id", name="uq_membership_community_person"),
        schema="residents",
    )
    op.execute("ALTER TABLE residents.membership ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE residents.membership FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON residents.membership "
        f"USING ({POLICY}) WITH CHECK ({POLICY})"
    )
    op.execute(f"CREATE POLICY by_account ON residents.membership FOR SELECT USING ({BY_ACCOUNT})")
    # A membership is written once and never edited or deleted. No role name is known here, so
    # revoke from every grantee except the table's owner.
    op.execute(
        """
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'residents' AND table_name = 'membership'
                      AND grantee <> current_user
            LOOP
                EXECUTE format(
                    'REVOKE UPDATE, DELETE ON residents.membership FROM %I', grantee_role);
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    op.drop_table("membership", schema="residents")
    op.drop_constraint(
        "uq_person_community_id_id_account_id", "person", schema="residents", type_="unique"
    )
