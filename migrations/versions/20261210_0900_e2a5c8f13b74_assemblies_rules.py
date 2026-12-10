"""assemblies rules: good-standing deadline and entry limit

Revision ID: e2a5c8f13b74
Revises: d1f4a7c92e5b
Create Date: 2026-12-10 09:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. The columns have server defaults,
so the previous code, which does not write them, keeps working.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e2a5c8f13b74"
down_revision: str | Sequence[str] | None = "d1f4a7c92e5b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_RULES = (
    "'unit_with_outstanding_items_may_vote', 'max_proxies_per_person', "
    "'min_notice_days', 'temporary_pass_days', 'tenant_may_enter_lottery', "
    "'max_people_per_tenant', 'max_tenants_per_unit', 'lottery_frequency', "
    "'coefficient_tolerance', 'max_active_visitor_qr_per_unit', 'max_active_passes_per_unit'"
)
NEW_RULES = OLD_RULES + ", 'outstanding_items_deadline_days', 'assembly_entry_limit_minutes'"


def _rule_known(rules: str) -> None:
    op.drop_constraint("ck_rule_change_rule_known", "rule_change", schema="communities")
    op.create_check_constraint(
        "ck_rule_change_rule_known", "rule_change", f"rule IN ({rules})", schema="communities"
    )


def upgrade() -> None:
    for column, default in (
        ("outstanding_items_deadline_days", "1"),
        ("assembly_entry_limit_minutes", "0"),
    ):
        op.add_column(
            "community_rules",
            sa.Column(column, sa.SmallInteger(), server_default=default, nullable=False),
            schema="communities",
        )
    op.create_check_constraint(
        "ck_community_rules_outstanding_items_deadline_days_range",
        "community_rules",
        "outstanding_items_deadline_days BETWEEN 1 AND 30",
        schema="communities",
    )
    op.create_check_constraint(
        "ck_community_rules_assembly_entry_limit_minutes_range",
        "community_rules",
        "assembly_entry_limit_minutes BETWEEN 0 AND 1440",
        schema="communities",
    )
    _rule_known(NEW_RULES)


def downgrade() -> None:
    connection = op.get_bind()
    # The table forces row-level security, which hides every row from a context-less owner that
    # cannot bypass it. `off` makes such an owner fail loudly instead of counting zero.
    connection.execute(sa.text("SET LOCAL row_security = off"))
    # Held until the end of this transaction: a writer of an audited change either committed
    # before the count or waits and fails once the constraint is narrower.
    connection.execute(sa.text("LOCK TABLE communities.rule_change IN SHARE ROW EXCLUSIVE MODE"))
    audited = connection.execute(
        sa.text(
            "SELECT count(*) FROM communities.rule_change WHERE rule IN "
            "('outstanding_items_deadline_days', 'assembly_entry_limit_minutes')"
        )
    ).scalar_one()
    if audited:
        # The audit is append-only history: it is never deleted to make a downgrade pass.
        raise RuntimeError(
            f"communities.rule_change has {audited} changes of the assembly rules; "
            "downgrading would erase that history"
        )
    _rule_known(OLD_RULES)
    op.drop_constraint(
        "ck_community_rules_assembly_entry_limit_minutes_range",
        "community_rules",
        schema="communities",
    )
    op.drop_constraint(
        "ck_community_rules_outstanding_items_deadline_days_range",
        "community_rules",
        schema="communities",
    )
    op.drop_column("community_rules", "assembly_entry_limit_minutes", schema="communities")
    op.drop_column("community_rules", "outstanding_items_deadline_days", schema="communities")
