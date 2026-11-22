"""create communities.community_rules and communities.rule_change with row-level security

Revision ID: c5e9a3b72d48
Revises: b4d8f2a61c37
Create Date: 2026-11-22 12:00:00.000000

The configurable rules of each community (no row means every default) and the
append-only audit of their changes (rule 16). No GRANTs: the default privileges of
scripts/app-role-grants.sql give the application role DML on new tables. This
migration then revokes UPDATE and DELETE on rule_change from every role but the
owner, as for coefficient_change; the grants script repeats the revoke.

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c5e9a3b72d48"
down_revision: str | Sequence[str] | None = "b4d8f2a61c37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "communities"
CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
RULES = (
    "'unit_with_outstanding_items_may_vote', 'max_proxies_per_person', 'min_notice_days', "
    "'temporary_pass_days', 'tenant_may_enter_lottery', 'max_people_per_tenant', "
    "'lottery_frequency'"
)


def _isolate(table: str) -> None:
    op.execute(f"ALTER TABLE {SCHEMA}.{table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {SCHEMA}.{table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY community_isolation ON {SCHEMA}.{table} "
        f"USING (community_id = {CONTEXT}) WITH CHECK (community_id = {CONTEXT})"
    )


def upgrade() -> None:
    op.create_table(
        "community_rules",
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("unit_with_outstanding_items_may_vote", sa.Boolean(), nullable=False),
        sa.Column("max_proxies_per_person", sa.SmallInteger(), nullable=False),
        sa.Column("min_notice_days", sa.SmallInteger(), nullable=False),
        sa.Column("temporary_pass_days", sa.SmallInteger(), nullable=False),
        sa.Column("tenant_may_enter_lottery", sa.Boolean(), nullable=False),
        sa.Column("max_people_per_tenant", sa.SmallInteger(), nullable=False),
        sa.Column("lottery_frequency", sa.String(length=20), nullable=False),
        sa.CheckConstraint(
            "max_proxies_per_person BETWEEN 0 AND 5",
            name=op.f("ck_community_rules_max_proxies_per_person_range"),
        ),
        sa.CheckConstraint(
            "min_notice_days BETWEEN 15 AND 60",
            name=op.f("ck_community_rules_min_notice_days_range"),
        ),
        sa.CheckConstraint(
            "temporary_pass_days BETWEEN 1 AND 2",
            name=op.f("ck_community_rules_temporary_pass_days_range"),
        ),
        sa.CheckConstraint(
            "max_people_per_tenant BETWEEN 0 AND 4",
            name=op.f("ck_community_rules_max_people_per_tenant_range"),
        ),
        sa.CheckConstraint(
            "lottery_frequency IN ('quarterly', 'semiannual', 'yearly')",
            name=op.f("ck_community_rules_lottery_frequency_allowed"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id"],
            [f"{SCHEMA}.community.id"],
            name=op.f("fk_community_rules_community_id_community"),
        ),
        sa.PrimaryKeyConstraint("community_id", name=op.f("pk_community_rules")),
        schema=SCHEMA,
    )
    _isolate("community_rules")

    op.create_table(
        "rule_change",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("rule", sa.String(length=64), nullable=False),
        sa.Column("previous_value", sa.String(length=20), nullable=False),
        sa.Column("new_value", sa.String(length=20), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"rule IN ({RULES})", name=op.f("ck_rule_change_rule_known")),
        sa.CheckConstraint(
            "previous_value <> new_value", name=op.f("ck_rule_change_value_changed")
        ),
        sa.ForeignKeyConstraint(
            ["community_id"],
            [f"{SCHEMA}.community.id"],
            name=op.f("fk_rule_change_community_id_community"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_change")),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_rule_change_community_id_changed_at",
        "rule_change",
        ["community_id", "changed_at"],
        unique=False,
        schema=SCHEMA,
    )
    _isolate("rule_change")
    # No role name is known here, so revoke from every grantee except the table's owner.
    op.execute(
        f"""
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = '{SCHEMA}' AND table_name = 'rule_change'
                      AND privilege_type IN ('UPDATE', 'DELETE') AND grantee <> current_user
            LOOP
                EXECUTE format(
                    'REVOKE UPDATE, DELETE ON {SCHEMA}.rule_change FROM %I', grantee_role
                );
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    op.drop_index("ix_rule_change_community_id_changed_at", table_name="rule_change", schema=SCHEMA)
    op.drop_table("rule_change", schema=SCHEMA)
    op.drop_table("community_rules", schema=SCHEMA)
