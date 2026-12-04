"""add communities.community_rules.max_tenants_per_unit

Revision ID: 63509ec6057f
Revises: 1ecd88aaf503
Create Date: 2026-12-04 10:00:00

The most tenants a unit may have at once (approved 2026-12-04, M8): default 2, from 1 to 6,
audited like every rule. `residents` reads it.

The column is NOT NULL with a server default, so the previous version of the code, which
inserts the rules row without naming the column, keeps working (root CLAUDE.md).
`rule_change.rule` must accept the new rule name for its audit.

Downgrade: `rule_change` is append-only history and is never deleted, as with the
coefficient tolerance (author, 2026-12-03). It refuses to run while audit rows of this rule
exist, and nothing changes. The values themselves go with the column. The check runs as the
owner role; see the tolerance migration for why a non-superuser owner still fails safely.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "63509ec6057f"
down_revision: str | Sequence[str] | None = "1ecd88aaf503"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "communities"
OLD_RULES = (
    "'unit_with_outstanding_items_may_vote', 'max_proxies_per_person', 'min_notice_days', "
    "'temporary_pass_days', 'tenant_may_enter_lottery', 'max_people_per_tenant', "
    "'lottery_frequency', 'coefficient_tolerance'"
)
NEW_RULES = f"{OLD_RULES}, 'max_tenants_per_unit'"


def upgrade() -> None:
    op.add_column(
        "community_rules",
        sa.Column("max_tenants_per_unit", sa.SmallInteger(), server_default="2", nullable=False),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        op.f("ck_community_rules_max_tenants_per_unit_range"),
        "community_rules",
        "max_tenants_per_unit BETWEEN 1 AND 6",
        schema=SCHEMA,
    )
    _replace_rule_known(NEW_RULES)


def downgrade() -> None:
    audited = (
        op.get_bind()
        .execute(
            sa.text(
                f"SELECT count(*) FROM {SCHEMA}.rule_change WHERE rule = 'max_tenants_per_unit'"
            )
        )
        .scalar_one()
    )
    if audited:
        raise RuntimeError(
            f"Cannot downgrade: {audited} audit record(s) of max_tenants_per_unit exist in "
            f"{SCHEMA}.rule_change, which is append-only history and is never deleted. "
            "Archive or otherwise resolve them first."
        )
    _replace_rule_known(OLD_RULES)
    op.drop_constraint(
        op.f("ck_community_rules_max_tenants_per_unit_range"),
        "community_rules",
        schema=SCHEMA,
        type_="check",
    )
    op.drop_column("community_rules", "max_tenants_per_unit", schema=SCHEMA)


def _replace_rule_known(rules: str) -> None:
    op.drop_constraint(
        op.f("ck_rule_change_rule_known"), "rule_change", schema=SCHEMA, type_="check"
    )
    op.create_check_constraint(
        op.f("ck_rule_change_rule_known"), "rule_change", f"rule IN ({rules})", schema=SCHEMA
    )
