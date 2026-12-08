"""gatehouse pending gate log

Revision ID: f7b1d4a69c5a
Revises: e6a0c3f58b49
Create Date: 2026-12-09 12:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. One new table, nothing else touched.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f7b1d4a69c5a"
down_revision: str | Sequence[str] | None = "e6a0c3f58b49"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression


def upgrade() -> None:
    op.create_table(
        "gate_event",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("gate_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("via", sa.String(length=10), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("visitor_ref", sa.Uuid(), nullable=True),
        sa.Column("document_hmac", sa.String(length=64), nullable=True),
        sa.Column("authorised_by", sa.Uuid(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('entry', 'exit')", name=op.f("ck_gate_event_kind_known")),
        sa.CheckConstraint(
            "via IN ('qr', 'pass', 'authorized', 'household')",
            name=op.f("ck_gate_event_via_known"),
        ),
        sa.CheckConstraint(
            "(via = 'authorized') = (authorised_by IS NOT NULL)",
            name=op.f("ck_gate_event_authorised_by_matches_via"),
        ),
        sa.CheckConstraint(
            "delivered_at IS NULL OR delivered_at >= occurred_at",
            name=op.f("ck_gate_event_delivered_after_event"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "gate_id"],
            ["gatehouse.gate.community_id", "gatehouse.gate.id"],
            name="fk_gate_event_community_id_gate",
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "visitor_ref"],
            ["gatehouse.visitor.community_id", "gatehouse.visitor.id"],
            name="fk_gate_event_community_id_visitor",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gate_event")),
        sa.UniqueConstraint("community_id", "id", name="uq_gate_event_community_id_id"),
        schema="gatehouse",
    )
    op.create_index(
        "ix_gate_event_pending",
        "gate_event",
        ["community_id", "occurred_at"],
        schema="gatehouse",
        postgresql_where=sa.text("delivered_at IS NULL"),
    )
    full = "gatehouse.gate_event"
    op.execute(f"ALTER TABLE {full} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {full} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {full} USING ({POLICY}) WITH CHECK ({POLICY})"
    )
    # Append-only: the application role inserts, reads, and sets `delivered_at`; nothing else.
    op.execute(
        """
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'gatehouse' AND table_name = 'gate_event'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE UPDATE, DELETE ON gatehouse.gate_event FROM %I',
                               grantee_role);
                EXECUTE format('GRANT UPDATE (delivered_at) ON gatehouse.gate_event TO %I',
                               grantee_role);
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    op.drop_table("gate_event", schema="gatehouse")
