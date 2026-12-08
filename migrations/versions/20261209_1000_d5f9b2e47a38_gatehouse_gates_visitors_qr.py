"""gatehouse gates, visitors and single-entry QR codes

Revision ID: d5f9b2e47a38
Revises: c4e8a1d36f27
Create Date: 2026-12-09 10:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. New schema, no existing table touched.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d5f9b2e47a38"
down_revision: str | Sequence[str] | None = "c4e8a1d36f27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression
TABLES = ("gate", "visitor", "visit_qr", "qr_entry")

# role privileges the application role must NOT keep (it is every grantee but the owner)
RESTRICT = {
    # table: (revoked, columns given back for UPDATE or None)
    "visitor": ("DELETE", None),
    "visit_qr": ("UPDATE, DELETE", "status, voided_at, void_reason"),
    "qr_entry": ("UPDATE, DELETE", None),
    "gate": ("UPDATE, DELETE", None),
}


def _restrict(table: str, revoked: str, columns: str | None) -> None:
    full = f"gatehouse.{table}"
    give_back = (
        ""
        if columns is None
        else f"EXECUTE format('GRANT UPDATE ({columns}) ON {full} TO %I', grantee_role);"
    )
    op.execute(
        f"""
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'gatehouse' AND table_name = '{table}'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE {revoked} ON {full} FROM %I', grantee_role);
                {give_back}
            END LOOP;
        END
        $revoke$
        """
    )


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema("gatehouse", if_not_exists=True))
    op.create_table(
        "gate",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.CheckConstraint(
            "name = btrim(name) AND char_length(name) BETWEEN 1 AND 100",
            name=op.f("ck_gate_name_clean"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gate")),
        sa.UniqueConstraint("community_id", "id", name="uq_gate_community_id_id"),
        sa.UniqueConstraint("community_id", "name", name="uq_gate_community_name"),
        schema="gatehouse",
    )
    op.create_table(
        "visitor",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=True),
        sa.Column("document", sa.String(length=20), nullable=True),
        sa.Column("document_hmac", sa.String(length=64), nullable=True),
        sa.Column("erased_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "name IS NULL OR char_length(name) BETWEEN 1 AND 100",
            name=op.f("ck_visitor_name_length"),
        ),
        sa.CheckConstraint(
            "(erased_at IS NULL) = (name IS NOT NULL)", name=op.f("ck_visitor_erased_has_no_name")
        ),
        sa.CheckConstraint(
            "erased_at IS NULL OR (document IS NULL AND document_hmac IS NULL)",
            name=op.f("ck_visitor_erased_has_no_document"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_visitor")),
        sa.UniqueConstraint("community_id", "id", name="uq_visitor_community_id_id"),
        schema="gatehouse",
    )
    op.create_table(
        "visit_qr",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("visitor_id", sa.Uuid(), nullable=False),
        sa.Column("issued_by", sa.Uuid(), nullable=False),
        sa.Column("valid_on", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("void_reason", sa.String(length=100), nullable=True),
        sa.Column("issued_ip", sa.String(length=32), nullable=True),
        sa.CheckConstraint("status IN ('active', 'void')", name=op.f("ck_visit_qr_status_known")),
        sa.CheckConstraint(
            "(status = 'void') = (voided_at IS NOT NULL)",
            name=op.f("ck_visit_qr_void_has_instant"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "visitor_id"],
            ["gatehouse.visitor.community_id", "gatehouse.visitor.id"],
            name="fk_visit_qr_community_id_visitor",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_visit_qr")),
        sa.UniqueConstraint("community_id", "id", name="uq_visit_qr_community_id_id"),
        schema="gatehouse",
    )
    op.create_index(
        "ix_visit_qr_community_id_unit_id",
        "visit_qr",
        ["community_id", "unit_id", "valid_on"],
        schema="gatehouse",
    )
    op.create_index(
        "ix_visit_qr_community_id_issued_by",
        "visit_qr",
        ["community_id", "issued_by", "issued_at"],
        schema="gatehouse",
    )
    op.create_index(
        "ix_visit_qr_community_id_issued_ip",
        "visit_qr",
        ["community_id", "issued_ip", "issued_at"],
        schema="gatehouse",
    )
    op.create_table(
        "qr_entry",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("qr_id", sa.Uuid(), nullable=False),
        sa.Column("gate_id", sa.Uuid(), nullable=False),
        sa.Column("entered_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["community_id", "qr_id"],
            ["gatehouse.visit_qr.community_id", "gatehouse.visit_qr.id"],
            name="fk_qr_entry_community_id_visit_qr",
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "gate_id"],
            ["gatehouse.gate.community_id", "gatehouse.gate.id"],
            name="fk_qr_entry_community_id_gate",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_qr_entry")),
        sa.UniqueConstraint("community_id", "qr_id", name="uq_qr_entry_community_qr"),
        schema="gatehouse",
    )
    for table in TABLES:
        full = f"gatehouse.{table}"
        op.execute(f"ALTER TABLE {full} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {full} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY community_isolation ON {full} USING ({POLICY}) WITH CHECK ({POLICY})"
        )
    for table, (revoked, columns) in RESTRICT.items():
        _restrict(table, revoked, columns)


def downgrade() -> None:
    op.drop_table("qr_entry", schema="gatehouse")
    op.drop_table("visit_qr", schema="gatehouse")
    op.drop_table("visitor", schema="gatehouse")
    op.drop_table("gate", schema="gatehouse")
    op.execute(sa.schema.DropSchema("gatehouse", if_exists=True))
