"""account_status csv upload keys

Revision ID: d074f08b4435
Revises: e90ce7fcbfe0
Create Date: 2026-12-08 05:18:58.728117

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d074f08b4435"
down_revision: str | Sequence[str] | None = "e90ce7fcbfe0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "account_status.csv_upload"
CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression


def upgrade() -> None:
    op.create_table(
        "csv_upload",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=5), nullable=False),
        sa.Column("body_sha256", sa.String(length=64), nullable=False),
        sa.Column("response", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_by_platform", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "body_sha256 ~ '^[0-9a-f]{64}$'", name=op.f("ck_csv_upload_body_sha256_format")
        ),
        sa.CheckConstraint("key ~ '^[A-Za-z0-9_-]{1,64}$'", name=op.f("ck_csv_upload_key_format")),
        sa.CheckConstraint("kind IN ('open', 'close')", name=op.f("ck_csv_upload_kind_known")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_csv_upload")),
        sa.UniqueConstraint("community_id", "key", name="uq_csv_upload_community_key"),
        schema="account_status",
    )
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {TABLE} USING ({POLICY}) WITH CHECK ({POLICY})"
    )
    # Written once, in the transaction that applied the file: no role but the owner may
    # rewrite or delete it. No role name is known here, so revoke from every grantee.
    op.execute(
        f"""
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'account_status' AND table_name = 'csv_upload'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE UPDATE, DELETE ON {TABLE} FROM %I', grantee_role);
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    op.drop_table("csv_upload", schema="account_status")
