"""shared.job: allow global jobs (no community)

Revision ID: e7a1c5d93f26
Revises: 5347a3767bdf
Create Date: 2026-11-30 10:00:00.000000

Approved 2026-11-30 (M7): a job with no community (an invitation email, the clean-up of
`identity.login_attempt`) has `community_id` NULL. The policy becomes
`community_id IS NOT DISTINCT FROM <context>`: inside a community it sees only that community's
jobs, exactly as before; outside any community it sees only global jobs and still no
community's. Writes follow the same expression.

Compatible with the previous version of the code while no global job exists: it only ever
writes jobs with a community. Once one exists, the previous code cannot run it (it would set a
community context of None), so deploy the new code everywhere before global jobs are due.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e7a1c5d93f26"
down_revision: str | Sequence[str] | None = "5347a3767bdf"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
STRICT = f"community_id = {CONTEXT}"
GLOBAL_AWARE = f"community_id IS NOT DISTINCT FROM {CONTEXT}"


def _policy(expression: str) -> None:
    op.execute("DROP POLICY community_isolation ON shared.job")
    op.execute(
        f"CREATE POLICY community_isolation ON shared.job "
        f"USING ({expression}) WITH CHECK ({expression})"
    )


def upgrade() -> None:
    op.alter_column("job", "community_id", nullable=True, schema="shared")
    _policy(GLOBAL_AWARE)


def downgrade() -> None:
    # A global job cannot exist under the old schema: it would have no community to run in.
    op.execute("DELETE FROM shared.job WHERE community_id IS NULL")
    op.alter_column("job", "community_id", nullable=False, schema="shared")
    _policy(STRICT)
