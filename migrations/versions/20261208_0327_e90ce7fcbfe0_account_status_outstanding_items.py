"""account_status outstanding items

Revision ID: e90ce7fcbfe0
Revises: e2a7b4c91d36
Create Date: 2026-12-08 03:27:06.950229

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e90ce7fcbfe0"
down_revision: str | Sequence[str] | None = "e2a7b4c91d36"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "account_status.outstanding_item"
CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema("account_status", if_not_exists=True))
    op.create_table(
        "outstanding_item",
        # Unit and account ids carry no foreign key: none crosses a module.
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.String(length=200), nullable=False),
        sa.Column("incurred_on", sa.Date(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("opened_by", sa.Uuid(), nullable=False),
        sa.Column("opened_by_platform", sa.Boolean(), nullable=False),
        sa.Column("closed_by", sa.Uuid(), nullable=True),
        sa.Column("closed_by_platform", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('administration_fee', 'fine', 'other')",
            name=op.f("ck_outstanding_item_kind_known"),
        ),
        sa.CheckConstraint(
            "(valid_until IS NULL) = (closed_by IS NULL)",
            name=op.f("ck_outstanding_item_closed_has_closer"),
        ),
        sa.CheckConstraint(
            "reason = btrim(reason) AND char_length(reason) BETWEEN 1 AND 200",
            name=op.f("ck_outstanding_item_reason_clean"),
        ),
        sa.CheckConstraint(
            "valid_until IS NULL OR valid_until >= valid_from",
            name=op.f("ck_outstanding_item_valid_range"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outstanding_item")),
        sa.UniqueConstraint("community_id", "id", name="uq_outstanding_item_community_id_id"),
        schema="account_status",
    )
    op.create_index(
        "ix_outstanding_item_community_id_unit_id",
        "outstanding_item",
        ["community_id", "unit_id", "valid_from"],
        unique=False,
        schema="account_status",
    )
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {TABLE} USING ({POLICY}) WITH CHECK ({POLICY})"
    )
    # An item is only ever closed: no role but the owner may delete it or rewrite anything but
    # `valid_until`, `closed_by` and `closed_by_platform`. No role name is known here, so
    # revoke from every grantee
    # except the table's owner and give back the two columns.
    op.execute(
        f"""
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'account_status' AND table_name = 'outstanding_item'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE UPDATE, DELETE ON {TABLE} FROM %I', grantee_role);
                EXECUTE format(
                    'GRANT UPDATE (valid_until, closed_by, closed_by_platform)'
                    ' ON {TABLE} TO %I', grantee_role);
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    op.drop_index(
        "ix_outstanding_item_community_id_unit_id",
        table_name="outstanding_item",
        schema="account_status",
    )
    op.drop_table("outstanding_item", schema="account_status")
    op.execute(sa.schema.DropSchema("account_status", if_exists=True))
