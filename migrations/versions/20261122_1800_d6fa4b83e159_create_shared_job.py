"""create shared.job, the job queue, with row-level security

Revision ID: d6fa4b83e159
Revises: c5e9a3b72d48
Create Date: 2026-11-22 18:00:00.000000

The application role gets DML through the default privileges of
scripts/app-role-grants.sql, as on every table. The job worker role (approved 2026-11-22:
BYPASSRLS, privileges on a few columns only) gets them here, through the fixed group role
`mi_conjunto_job_worker`, which scripts/app-role-grants.sql creates before any migration:
the grant names a fixed group, never an environment's login role. The worker reads only
ids, communities, states and times; never `kind` or `payload`.

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d6fa4b83e159"
down_revision: str | Sequence[str] | None = "c5e9a3b72d48"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "shared"
WORKER_GROUP = "mi_conjunto_job_worker"
CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(
        f"""
        DO $check$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{WORKER_GROUP}') THEN
                RAISE EXCEPTION 'Role {WORKER_GROUP} is missing: run scripts/create-app-role.sh';
            END IF;
        END
        $check$
        """
    )
    op.execute(sa.schema.CreateSchema(SCHEMA, if_not_exists=True))
    op.create_table(
        "job",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=100), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("attempts", sa.SmallInteger(), nullable=False),
        sa.Column("run_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.CheckConstraint("kind = btrim(kind) AND kind <> ''", name=op.f("ck_job_kind_not_blank")),
        sa.CheckConstraint(
            "status IN ('pending', 'done', 'failed')", name=op.f("ck_job_status_known")
        ),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_job_attempts_not_negative")),
        sa.CheckConstraint(
            "(status = 'pending') = (finished_at IS NULL)",
            name=op.f("ck_job_finished_iff_not_pending"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job")),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_job_pending_run_after",
        "job",
        ["run_after"],
        unique=False,
        schema=SCHEMA,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.execute(f"ALTER TABLE {SCHEMA}.job ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {SCHEMA}.job FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {SCHEMA}.job "
        f"USING (community_id = {CONTEXT}) WITH CHECK (community_id = {CONTEXT})"
    )
    op.execute(f"GRANT USAGE ON SCHEMA {SCHEMA} TO {WORKER_GROUP}")
    op.execute(
        f"GRANT SELECT (id, community_id, status, run_after, attempts), "
        f"UPDATE (status, run_after, attempts, finished_at, last_error) "
        f"ON {SCHEMA}.job TO {WORKER_GROUP}"
    )


def downgrade() -> None:
    op.drop_index("ix_job_pending_run_after", table_name="job", schema=SCHEMA)
    op.drop_table("job", schema=SCHEMA)
    op.execute(f"REVOKE ALL ON SCHEMA {SCHEMA} FROM {WORKER_GROUP}")
    op.execute(sa.schema.DropSchema(SCHEMA))
