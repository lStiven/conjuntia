"""gatehouse packages

Revision ID: a8c2e5b70d6b
Revises: f7b1d4a69c5a
Create Date: 2026-12-09 13:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. One new table, and the gate log's two
checks accept one more value (an older version never writes it).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a8c2e5b70d6b"
down_revision: str | Sequence[str] | None = "f7b1d4a69c5a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression


def upgrade() -> None:
    op.create_table(
        "package",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("gate_id", sa.Uuid(), nullable=False),
        sa.Column("description", sa.String(length=100), nullable=False),
        sa.Column("received_by", sa.Uuid(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_to", sa.Uuid(), nullable=True),
        sa.Column("delivered_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "description = btrim(description) AND char_length(description) BETWEEN 1 AND 100",
            name=op.f("ck_package_description_clean"),
        ),
        sa.CheckConstraint(
            "(delivered_at IS NULL) = (delivered_to IS NULL) "
            "AND (delivered_at IS NULL) = (delivered_by IS NULL)",
            name=op.f("ck_package_delivery_complete"),
        ),
        sa.CheckConstraint(
            "delivered_at IS NULL OR delivered_at >= received_at",
            name=op.f("ck_package_delivered_after_received"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "gate_id"],
            ["gatehouse.gate.community_id", "gatehouse.gate.id"],
            name="fk_package_community_id_gate",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_package")),
        sa.UniqueConstraint("community_id", "id", name="uq_package_community_id_id"),
        schema="gatehouse",
    )
    op.create_index(
        "ix_package_community_id_unit_id",
        "package",
        ["community_id", "unit_id", "received_at"],
        schema="gatehouse",
    )
    op.create_index(
        "ix_package_pending",
        "package",
        ["community_id", "received_at"],
        schema="gatehouse",
        postgresql_where=sa.text("delivered_at IS NULL"),
    )
    full = "gatehouse.package"
    op.execute(f"ALTER TABLE {full} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {full} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {full} USING ({POLICY}) WITH CHECK ({POLICY})"
    )
    # Never deleted; the application role updates only the three columns of the delivery.
    op.execute(
        """
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'gatehouse' AND table_name = 'package'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE UPDATE, DELETE ON gatehouse.package FROM %I',
                               grantee_role);
                EXECUTE format(
                    'GRANT UPDATE (delivered_at, delivered_to, delivered_by) '
                    'ON gatehouse.package TO %I', grantee_role);
            END LOOP;
        END
        $revoke$
        """
    )
    # The gate log also records the arrival of a package.
    op.drop_constraint(op.f("ck_gate_event_kind_known"), "gate_event", schema="gatehouse")
    op.create_check_constraint(
        op.f("ck_gate_event_kind_known"),
        "gate_event",
        "kind IN ('entry', 'exit', 'package')",
        schema="gatehouse",
    )
    op.drop_constraint(op.f("ck_gate_event_via_known"), "gate_event", schema="gatehouse")
    op.create_check_constraint(
        op.f("ck_gate_event_via_known"),
        "gate_event",
        "via IN ('qr', 'pass', 'authorized', 'household', 'package')",
        schema="gatehouse",
    )
    op.create_check_constraint(
        op.f("ck_gate_event_package_kind_matches_via"),
        "gate_event",
        "(kind = 'package') = (via = 'package')",
        schema="gatehouse",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_gate_event_package_kind_matches_via"), "gate_event", schema="gatehouse"
    )
    # Narrowing the checks fails while a package event exists: history is never erased.
    op.drop_constraint(op.f("ck_gate_event_via_known"), "gate_event", schema="gatehouse")
    op.create_check_constraint(
        op.f("ck_gate_event_via_known"),
        "gate_event",
        "via IN ('qr', 'pass', 'authorized', 'household')",
        schema="gatehouse",
    )
    op.drop_constraint(op.f("ck_gate_event_kind_known"), "gate_event", schema="gatehouse")
    op.create_check_constraint(
        op.f("ck_gate_event_kind_known"),
        "gate_event",
        "kind IN ('entry', 'exit')",
        schema="gatehouse",
    )
    op.drop_table("package", schema="gatehouse")
