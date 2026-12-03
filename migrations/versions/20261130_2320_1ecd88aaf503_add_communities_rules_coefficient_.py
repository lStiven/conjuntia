"""add communities.community_rules.coefficient_tolerance

Revision ID: 1ecd88aaf503
Revises: f3b8d1a7c924
Create Date: 2026-11-30 23:20:50.878231

The coefficient tolerance (approved 2026-11-30): a per-community rule, a percentage from 0
to 1 with three decimals, default 0.050. A community's units may total up to 100 % plus it.

The column is NOT NULL with a server default, so the previous version of the code, which
inserts the default rules row without naming the column, keeps working (root CLAUDE.md).
`rule_change.rule` must accept the new rule name for its audit.

Downgrade (approved by the author, 2026-12-03): `rule_change` is append-only history, so the
downgrade never deletes from it. The previous constraint does not know the new rule name, so
the downgrade refuses to run while audit rows of the tolerance exist, and nothing changes. The
operator decides what to do with that history first. The tolerance values themselves go with
the column.

It also refuses while any community's coefficients total more than 100 % (author, 2026-12-03,
after a review finding): the previous code caps the total at 100 %, and a load that used the
default tolerance leaves no audit record. Run it with the code that knows the tolerance
stopped, so nothing writes between the check and the downgrade.

The check runs as the owner role. `rule_change` has forced row-level security and the
downgrade sets no community, so a non-superuser owner would count 0 rows; the constraint
that is recreated afterwards then fails on any row that remains and the downgrade aborts as a
whole, which is a safe failure.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "1ecd88aaf503"
down_revision: str | Sequence[str] | None = "f3b8d1a7c924"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "communities"
OLD_RULES = (
    "'unit_with_outstanding_items_may_vote', 'max_proxies_per_person', 'min_notice_days', "
    "'temporary_pass_days', 'tenant_may_enter_lottery', 'max_people_per_tenant', "
    "'lottery_frequency'"
)
NEW_RULES = f"{OLD_RULES}, 'coefficient_tolerance'"


def upgrade() -> None:
    op.add_column(
        "community_rules",
        sa.Column(
            "coefficient_tolerance",
            sa.Numeric(precision=4, scale=3),
            server_default="0.050",
            nullable=False,
        ),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        op.f("ck_community_rules_coefficient_tolerance_range"),
        "community_rules",
        "coefficient_tolerance BETWEEN 0 AND 1",
        schema=SCHEMA,
    )
    op.drop_constraint(
        op.f("ck_rule_change_rule_known"), "rule_change", schema=SCHEMA, type_="check"
    )
    op.create_check_constraint(
        op.f("ck_rule_change_rule_known"),
        "rule_change",
        f"rule IN ({NEW_RULES})",
        schema=SCHEMA,
    )


def downgrade() -> None:
    # The previous code caps a community's coefficients at exactly 100 %, and a load may have
    # used the default tolerance without leaving any audit record. Back on that code, a write
    # that leaves the total above 100 % would be rejected until someone corrects coefficients,
    # so the operator reconciles them first (the coefficients come from the community's
    # regulation: the downgrade never adjusts them).
    above_cap = (
        op.get_bind()
        .execute(
            sa.text(
                f"SELECT count(*) FROM (SELECT 1 FROM {SCHEMA}.unit GROUP BY community_id "
                "HAVING sum(coefficient) > 100) AS above"
            )
        )
        .scalar_one()
    )
    if above_cap:
        raise RuntimeError(
            f"Cannot downgrade: {above_cap} community(ies) have coefficients that total more "
            "than 100 %, which the previous version rejects on every write. Correct them "
            "first; the downgrade never adjusts coefficients."
        )
    audited = (
        op.get_bind()
        .execute(
            sa.text(
                f"SELECT count(*) FROM {SCHEMA}.rule_change WHERE rule = 'coefficient_tolerance'"
            )
        )
        .scalar_one()
    )
    if audited:
        raise RuntimeError(
            f"Cannot downgrade: {audited} audit record(s) of the coefficient tolerance exist in "
            f"{SCHEMA}.rule_change, which is append-only history and is never deleted. "
            "Archive or otherwise resolve them first."
        )
    op.drop_constraint(
        op.f("ck_rule_change_rule_known"), "rule_change", schema=SCHEMA, type_="check"
    )
    op.create_check_constraint(
        op.f("ck_rule_change_rule_known"),
        "rule_change",
        f"rule IN ({OLD_RULES})",
        schema=SCHEMA,
    )
    op.drop_constraint(
        op.f("ck_community_rules_coefficient_tolerance_range"),
        "community_rules",
        schema=SCHEMA,
        type_="check",
    )
    op.drop_column("community_rules", "coefficient_tolerance", schema=SCHEMA)
