"""account_status: let the application role clear expired idempotency keys

Revision ID: b7d2e9a41c63
Revises: a3f5c8d27b19
Create Date: 2026-12-08 14:30:00.000000

`csv_upload` rows are kept for at least 30 days and then cleared by the upload repository, each
community's own, under row-level security (approved 2026-12-08, see `account_status/CLAUDE.md`).
The previous migration had revoked `UPDATE` and `DELETE` from every grantee; this one gives
`DELETE` back to the roles that write the table (those holding `INSERT`) and keeps `UPDATE`
revoked. No role name is known here, like in that migration. `scripts/app-role-grants.sql` says
the same on every run.

Compatible with the previous version of the code: it never deletes, so an extra privilege changes
nothing for it.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b7d2e9a41c63"
down_revision: str | Sequence[str] | None = "a3f5c8d27b19"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "account_status.csv_upload"


def _each_writer(statement: str) -> str:
    return f"""
        DO $each$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'account_status' AND table_name = 'csv_upload'
                      AND privilege_type = 'INSERT' AND grantee <> current_user
            LOOP
                EXECUTE format('{statement}', grantee_role);
            END LOOP;
        END
        $each$
        """


def upgrade() -> None:
    op.execute(_each_writer(f"GRANT DELETE ON {TABLE} TO %I"))


def downgrade() -> None:
    op.execute(_each_writer(f"REVOKE DELETE ON {TABLE} FROM %I"))
