"""start the refresh-token clean-up

Revision ID: f3b8d1a7c924
Revises: c61211c6d142
Create Date: 2026-11-30 20:00:00.000000

M7 (approved 2026-11-23, mechanism of 2026-11-30): a recurring global job deletes the sessions
that ended more than 30 days ago. No schema change: this queues the first run, due in an hour
(not at once, for the reason given in 20261130_1807: a copy of the previous code that still
serves the cron cannot run it and would fail it for good). The job runner restarts the chain if
it ever breaks.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f3b8d1a7c924"
down_revision: str | Sequence[str] | None = "c61211c6d142"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO shared.job (id, community_id, kind, payload, status, attempts, run_after,
                                created_at)
        SELECT gen_random_uuid(), NULL, 'identity.purge_refresh_tokens', '{}'::jsonb, 'pending',
               0, now() + interval '1 hour', now()
        WHERE NOT EXISTS (
            SELECT 1 FROM shared.job
            WHERE kind = 'identity.purge_refresh_tokens' AND status = 'pending'
        )
        """
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM shared.job WHERE kind = 'identity.purge_refresh_tokens' AND status = 'pending'"
    )
