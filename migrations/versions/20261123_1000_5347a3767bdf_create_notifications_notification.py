"""create notifications.notification, the text of each notification stored once

Revision ID: 5347a3767bdf
Revises: b6b58be7e327
Create Date: 2026-11-23 10:00:00.000000

The text of a notification is stored once (approved 2026-11-22); each recipient's job carries
only its id. Row-level security with the approved policy. Append-only: no GRANTs here, the
default privileges of scripts/app-role-grants.sql give the application role DML on new tables,
and this migration then revokes UPDATE and DELETE from every role but the owner; the grants
script repeats the revoke, so running it again does not restore them. The job worker role
gets nothing. Retention of the text is decided with M10/M11 (ROADMAP, "Retention and audit").

The length checks are written as literals on purpose: a migration is frozen, so changing
`SUBJECT_MAX_LENGTH` or `BODY_MAX_LENGTH` later needs a new migration.

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5347a3767bdf"
down_revision: str | Sequence[str] | None = "b6b58be7e327"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "notifications"
CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "notification",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "btrim(subject) <> '' AND char_length(subject) <= 200",
            name=op.f("ck_notification_subject_length"),
        ),
        sa.CheckConstraint(
            "btrim(body) <> '' AND char_length(body) <= 10000",
            name=op.f("ck_notification_body_length"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notification")),
        sa.UniqueConstraint("community_id", "id", name=op.f("uq_notification_community_id_id")),
        schema=SCHEMA,
    )
    op.execute(f"ALTER TABLE {SCHEMA}.notification ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {SCHEMA}.notification FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {SCHEMA}.notification "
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
                WHERE table_schema = '{SCHEMA}' AND table_name = 'notification'
                      AND privilege_type IN ('UPDATE', 'DELETE') AND grantee <> current_user
            LOOP
                EXECUTE format(
                    'REVOKE UPDATE, DELETE ON {SCHEMA}.notification FROM %I', grantee_role
                );
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    op.drop_table("notification", schema=SCHEMA)
