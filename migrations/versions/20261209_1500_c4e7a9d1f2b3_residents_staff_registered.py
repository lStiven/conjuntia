"""residents staff registered

Revision ID: c4e7a9d1f2b3
Revises: b9d3f6c81e7c
Create Date: 2026-12-09 15:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md): add before you
remove, and never rename in a single step. The change log accepts one more action
(`staff_registered`, a person registered with no unit; an older version never writes it), which
names no relation, and a partial index serves the hourly cap on staff registrations.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4e7a9d1f2b3"
down_revision: str | Sequence[str] | None = "b9d3f6c81e7c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIONS = (
    "'person_registered', 'relation_started', 'relation_closed', 'relation_cancelled', "
    "'lease_end_changed', 'lease_not_renewing', 'lease_dates_changed'"
)


def _checks(actions: str, without_relation: str) -> None:
    op.drop_constraint(op.f("ck_change_log_relation_named"), "change_log", schema="residents")
    op.drop_constraint(op.f("ck_change_log_action_known"), "change_log", schema="residents")
    op.create_check_constraint(
        op.f("ck_change_log_action_known"),
        "change_log",
        f"action IN ({actions})",
        schema="residents",
    )
    op.create_check_constraint(
        op.f("ck_change_log_relation_named"),
        "change_log",
        f"(action IN ({without_relation})) = (relation_id IS NULL)",
        schema="residents",
    )


def upgrade() -> None:
    _checks(f"{ACTIONS}, 'staff_registered'", "'person_registered', 'staff_registered'")
    op.create_index(
        "ix_change_log_staff",
        "change_log",
        ["community_id", "at"],
        schema="residents",
        postgresql_where=sa.text("action = 'staff_registered'"),
    )


def downgrade() -> None:
    op.drop_index("ix_change_log_staff", table_name="change_log", schema="residents")
    # Narrowing the check fails while a staff_registered row exists: history is never erased.
    _checks(ACTIONS, "'person_registered'")
