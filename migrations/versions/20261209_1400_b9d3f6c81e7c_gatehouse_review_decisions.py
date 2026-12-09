"""gatehouse review decisions

Revision ID: b9d3f6c81e7c
Revises: a8c2e5b70d6b
Create Date: 2026-12-09 14:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md): add before you
remove, and never rename in a single step. The gate log accepts one more kind (`handover`, a
package given to a resident; an older version never writes it), an index finds a unit's events,
and the application role may also clear `document_hmac` of an event once it is delivered.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b9d3f6c81e7c"
down_revision: str | Sequence[str] | None = "a8c2e5b70d6b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

GRANT_BODY = """
    DO $grants$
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
            EXECUTE format('GRANT UPDATE ({columns}) ON gatehouse.gate_event TO %I',
                           grantee_role);
        END LOOP;
    END
    $grants$
"""


def upgrade() -> None:
    op.drop_constraint(
        op.f("ck_gate_event_package_kind_matches_via"), "gate_event", schema="gatehouse"
    )
    op.drop_constraint(op.f("ck_gate_event_kind_known"), "gate_event", schema="gatehouse")
    op.create_check_constraint(
        op.f("ck_gate_event_kind_known"),
        "gate_event",
        "kind IN ('entry', 'exit', 'package', 'handover')",
        schema="gatehouse",
    )
    op.create_check_constraint(
        op.f("ck_gate_event_package_kind_matches_via"),
        "gate_event",
        "(kind IN ('package', 'handover')) = (via = 'package')",
        schema="gatehouse",
    )
    op.create_index(
        "ix_gate_event_unit",
        "gate_event",
        ["community_id", "unit_id", "occurred_at"],
        schema="gatehouse",
    )
    # A delivered event keeps no document HMAC in Postgres: DynamoDB's copy has its own TTL.
    op.execute(sa.text(GRANT_BODY.format(columns="delivered_at, document_hmac")))


def downgrade() -> None:
    op.execute(sa.text(GRANT_BODY.format(columns="delivered_at")))
    op.drop_index("ix_gate_event_unit", table_name="gate_event", schema="gatehouse")
    op.drop_constraint(
        op.f("ck_gate_event_package_kind_matches_via"), "gate_event", schema="gatehouse"
    )
    # Narrowing the check fails while a handover event exists: history is never erased.
    op.drop_constraint(op.f("ck_gate_event_kind_known"), "gate_event", schema="gatehouse")
    op.create_check_constraint(
        op.f("ck_gate_event_kind_known"),
        "gate_event",
        "kind IN ('entry', 'exit', 'package')",
        schema="gatehouse",
    )
    op.create_check_constraint(
        op.f("ck_gate_event_package_kind_matches_via"),
        "gate_event",
        "(kind = 'package') = (via = 'package')",
        schema="gatehouse",
    )
