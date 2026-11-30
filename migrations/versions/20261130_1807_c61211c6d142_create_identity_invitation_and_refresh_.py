"""create identity.invitation and identity.refresh_token; start the login-attempt clean-up

M7. `invitation` holds no token: it is derived from the id with a secret key. `refresh_token`
holds only the SHA-256 of each token. The clean-up of `identity.login_attempt` is a global job
that queues its own successor every hour; this migration queues the first one, due in an hour
(not at once): a copy of the previous code that still serves the cron during the deploy cannot run
a global job, and would fail it for good, so the chain would never start (a global job has
no community, so the owner role can write it under the policy of 20261130_1000).

Revision ID: c61211c6d142
Revises: e7a1c5d93f26
Create Date: 2026-11-30 18:07:24.793888

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c61211c6d142"
down_revision: str | Sequence[str] | None = "e7a1c5d93f26"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "invitation",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "full_name = btrim(full_name) AND full_name <> ''",
            name=op.f("ck_invitation_name_not_blank"),
        ),
        sa.CheckConstraint(
            "NOT (used_at IS NOT NULL AND superseded_at IS NOT NULL)",
            name=op.f("ck_invitation_used_xor_superseded"),
        ),
        sa.CheckConstraint(
            "email = lower(btrim(email))", name=op.f("ck_invitation_email_normalized")
        ),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_invitation_valid_period")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invitation")),
        schema="identity",
    )
    op.create_index(
        "uq_invitation_open_email",
        "invitation",
        ["email"],
        unique=True,
        schema="identity",
        postgresql_where=sa.text("used_at IS NULL AND superseded_at IS NULL"),
    )
    op.create_table(
        "refresh_token",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.Column("family_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("expires_at > issued_at", name=op.f("ck_refresh_token_valid_period")),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["identity.account.id"],
            name=op.f("fk_refresh_token_account_id_account"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_token")),
        sa.UniqueConstraint("digest", name=op.f("uq_refresh_token_digest")),
        schema="identity",
    )
    op.create_index(
        "ix_refresh_token_family_id",
        "refresh_token",
        ["family_id"],
        unique=False,
        schema="identity",
    )
    # An invitation is closed with used_at or superseded_at, never deleted. No role name is known
    # here, so revoke from every grantee except the table's owner (scripts/app-role-grants.sql
    # repeats it, so running that again does not restore it).
    op.execute(
        """
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'identity' AND table_name = 'invitation'
                      AND privilege_type = 'DELETE' AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE DELETE ON identity.invitation FROM %I', grantee_role);
            END LOOP;
        END
        $revoke$
        """
    )
    op.execute(
        """
        INSERT INTO shared.job (id, community_id, kind, payload, status, attempts, run_after,
                                created_at)
        SELECT gen_random_uuid(), NULL, 'identity.purge_login_attempts', '{}'::jsonb, 'pending',
               0, now() + interval '1 hour', now()
        WHERE NOT EXISTS (
            SELECT 1 FROM shared.job
            WHERE kind = 'identity.purge_login_attempts' AND status = 'pending'
        )
        """
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM shared.job WHERE kind = 'identity.purge_login_attempts' AND status = 'pending'"
    )
    op.drop_index("ix_refresh_token_family_id", table_name="refresh_token", schema="identity")
    op.drop_table("refresh_token", schema="identity")
    op.drop_index(
        "uq_invitation_open_email",
        table_name="invitation",
        schema="identity",
        postgresql_where=sa.text("used_at IS NULL AND superseded_at IS NULL"),
    )
    op.drop_table("invitation", schema="identity")
