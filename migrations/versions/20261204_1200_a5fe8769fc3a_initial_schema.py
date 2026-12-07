"""initial schema: every module's tables

Revision ID: a5fe8769fc3a
Revises:
Create Date: 2026-12-04 12:00:00.000000

The history was restarted on 2026-12-04 (author's decision, before any production
deployment): this one migration replaces the sixteen written during M1 to M8.1. From here on,
every change is a new migration on top of it, and migrations stay reversible and compatible
with the previous version of the code (root CLAUDE.md).

A database migrated with the old history (stamped with a revision that no longer exists) is
rebuilt once, by the author (the agent guard blocks dropping databases): drop and create the
database, run `scripts/create-app-role.sh` against it (default privileges are per database),
then `just migrate`. Never `alembic stamp` it: that would skip tables the old history lacked.

What autogenerate does not write, done by hand below:

- `btree_gist`, for the exclusion constraints of `residents.person_unit` (a trusted
  extension, so the owner role can create it). The downgrade leaves it: other objects may use
  it.
- One schema per module.
- Row-level security (`ENABLE`, `FORCE` and the approved `community_isolation` policy) on
  every table with `community_id`. `shared.job` uses `IS NOT DISTINCT FROM` so global jobs
  (no community) are seen only outside any community (approved 2026-11-30).
- No GRANTs to the application role: the default privileges of scripts/app-role-grants.sql
  give it DML on new tables. Then the privileges it must never have are revoked from every
  grantee except the owner (append-only audits; history closed, never deleted), and the
  grants script repeats those revokes.
- The job worker role, through the fixed group `mi_conjunto_job_worker` (created by
  scripts/app-role-grants.sql before any migration), gets a few columns of `shared.job` only
  (approved 2026-11-22). It reads ids, communities, states and times; never `kind` or
  `payload`.
- The first run of the recurring global clean-up jobs, due in an hour.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a5fe8769fc3a"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMAS = ("shared", "identity", "communities", "residents", "notifications")
WORKER_GROUP = "mi_conjunto_job_worker"
CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
STRICT = f"community_id = {CONTEXT}"
GLOBAL_AWARE = f"community_id IS NOT DISTINCT FROM {CONTEXT}"
# Table with `community_id` -> its policy expression.
ISOLATED = {
    "shared.job": GLOBAL_AWARE,
    "communities.community_rules": STRICT,
    "communities.rule_change": STRICT,
    "communities.unit": STRICT,
    "communities.coefficient_change": STRICT,
    "residents.person": STRICT,
    "residents.person_unit": STRICT,
    "residents.change_log": STRICT,
    "notifications.notification": STRICT,
}
# Table -> privileges no role but the owner has on it.
REVOKED = {
    "identity.invitation": "DELETE",
    "communities.unit": "DELETE",
    "communities.rule_change": "UPDATE, DELETE",
    "communities.coefficient_change": "UPDATE, DELETE",
    "residents.person": "DELETE",
    "residents.person_unit": "DELETE",
    "residents.change_log": "UPDATE, DELETE",
    "notifications.notification": "UPDATE, DELETE",
}
GLOBAL_JOBS = ("identity.purge_login_attempts", "identity.purge_refresh_tokens")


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
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    for schema in SCHEMAS:
        op.execute(sa.schema.CreateSchema(schema, if_not_exists=True))
    _shared()
    _identity()
    _communities()
    _residents()
    _notifications()
    for table, expression in ISOLATED.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY community_isolation ON {table} "
            f"USING ({expression}) WITH CHECK ({expression})"
        )
    for table, privileges in REVOKED.items():
        schema, name = table.split(".")
        # No role name is known here, so revoke from every grantee except the table's owner.
        op.execute(
            f"""
            DO $revoke$
            DECLARE
                grantee_role text;
            BEGIN
                FOR grantee_role IN
                    SELECT DISTINCT grantee FROM information_schema.role_table_grants
                    WHERE table_schema = '{schema}' AND table_name = '{name}'
                          AND grantee <> current_user
                LOOP
                    EXECUTE format('REVOKE {privileges} ON {table} FROM %I', grantee_role);
                END LOOP;
            END
            $revoke$
            """
        )
    op.execute(f"GRANT USAGE ON SCHEMA shared TO {WORKER_GROUP}")
    op.execute(
        "GRANT SELECT (id, community_id, status, run_after, attempts), "
        "UPDATE (status, run_after, attempts, finished_at, last_error) "
        f"ON shared.job TO {WORKER_GROUP}"
    )
    # Due in an hour, not at once: a copy of the previous code still serving the cron could
    # not run them and would fail them for good. The job runner restarts a broken chain.
    for kind in GLOBAL_JOBS:
        op.execute(
            f"""
            INSERT INTO shared.job (id, community_id, kind, payload, status, attempts,
                                    run_after, created_at)
            SELECT gen_random_uuid(), NULL, '{kind}', '{{}}'::jsonb, 'pending', 0,
                   now() + interval '1 hour', now()
            WHERE NOT EXISTS (
                SELECT 1 FROM shared.job WHERE kind = '{kind}' AND status = 'pending'
            )
            """
        )


def downgrade() -> None:
    op.drop_table("send_slot", schema="notifications")
    op.drop_table("notification", schema="notifications")
    op.drop_index("ix_change_log_community_id_at", table_name="change_log", schema="residents")
    op.drop_table("change_log", schema="residents")
    op.drop_index(
        "ix_person_unit_community_id_unit_id", table_name="person_unit", schema="residents"
    )
    op.drop_index(
        "ix_person_unit_community_id_person_id", table_name="person_unit", schema="residents"
    )
    op.drop_table("person_unit", schema="residents")
    op.drop_table("person", schema="residents")
    op.drop_index(
        "ix_coefficient_change_community_id_unit_id",
        table_name="coefficient_change",
        schema="communities",
    )
    op.drop_table("coefficient_change", schema="communities")
    op.drop_table("unit", schema="communities")
    op.drop_index(
        "ix_rule_change_community_id_changed_at", table_name="rule_change", schema="communities"
    )
    op.drop_table("rule_change", schema="communities")
    op.drop_table("community_rules", schema="communities")
    op.drop_table("community", schema="communities")
    op.drop_index("ix_refresh_token_family_id", table_name="refresh_token", schema="identity")
    op.drop_table("refresh_token", schema="identity")
    op.drop_index(
        "uq_platform_administrator_open_grant",
        table_name="platform_administrator",
        schema="identity",
        postgresql_where=sa.text("valid_until IS NULL"),
    )
    op.drop_table("platform_administrator", schema="identity")
    op.drop_index("ix_login_attempt_ip_attempted_at", table_name="login_attempt", schema="identity")
    op.drop_index(
        "ix_login_attempt_email_attempted_at", table_name="login_attempt", schema="identity"
    )
    op.drop_table("login_attempt", schema="identity")
    op.drop_index(
        "uq_invitation_open_email",
        table_name="invitation",
        schema="identity",
        postgresql_where=sa.text("used_at IS NULL AND superseded_at IS NULL"),
    )
    op.drop_table("invitation", schema="identity")
    op.drop_table("account", schema="identity")
    op.drop_index("ix_job_pending_run_after", table_name="job", schema="shared")
    op.drop_table("job", schema="shared")
    op.execute(f"REVOKE ALL ON SCHEMA shared FROM {WORKER_GROUP}")
    for schema in reversed(SCHEMAS):
        op.execute(sa.schema.DropSchema(schema))


def _shared() -> None:
    op.create_table(
        "job",
        sa.Column("id", sa.Uuid(), nullable=False),
        # NULL for a global job (approved 2026-11-30).
        sa.Column("community_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=100), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("attempts", sa.SmallInteger(), nullable=False),
        sa.Column("run_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.CheckConstraint(
            "(status = 'pending') = (finished_at IS NULL)",
            name=op.f("ck_job_finished_iff_not_pending"),
        ),
        sa.CheckConstraint("kind = btrim(kind) AND kind <> ''", name=op.f("ck_job_kind_not_blank")),
        sa.CheckConstraint(
            "status IN ('pending', 'done', 'failed')", name=op.f("ck_job_status_known")
        ),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_job_attempts_not_negative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job")),
        schema="shared",
    )
    op.create_index(
        "ix_job_pending_run_after",
        "job",
        ["run_after"],
        unique=False,
        schema="shared",
        postgresql_where=sa.text("status = 'pending'"),
    )


def _identity() -> None:
    op.create_table(
        "account",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "full_name = btrim(full_name) AND full_name <> ''",
            name=op.f("ck_account_name_not_blank"),
        ),
        sa.CheckConstraint("email = lower(btrim(email))", name=op.f("ck_account_email_normalized")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_account")),
        sa.UniqueConstraint("email", name=op.f("uq_account_email")),
        schema="identity",
    )
    op.create_table(
        "invitation",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "full_name = btrim(full_name) AND full_name <> ''",
            name=op.f("ck_invitation_name_not_blank"),
        ),
        sa.CheckConstraint(
            "NOT (used_at IS NOT NULL AND superseded_at IS NOT NULL)",
            name=op.f("ck_invitation_used_xor_superseded"),
        ),
        sa.CheckConstraint(
            "email = lower(btrim(email))", name=op.f("ck_invitation_email_normalized")
        ),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_invitation_valid_period")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invitation")),
        schema="identity",
    )
    op.create_index(
        "uq_invitation_open_email",
        "invitation",
        ["email"],
        unique=True,
        schema="identity",
        postgresql_where=sa.text("used_at IS NULL AND superseded_at IS NULL"),
    )
    op.create_table(
        "login_attempt",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("ip", sa.String(length=45), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_login_attempt")),
        schema="identity",
    )
    op.create_index(
        "ix_login_attempt_email_attempted_at",
        "login_attempt",
        ["email", "attempted_at"],
        unique=False,
        schema="identity",
    )
    op.create_index(
        "ix_login_attempt_ip_attempted_at",
        "login_attempt",
        ["ip", "attempted_at"],
        unique=False,
        schema="identity",
    )
    op.create_table(
        "platform_administrator",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "valid_until IS NULL OR valid_until > valid_from",
            name=op.f("ck_platform_administrator_valid_period"),
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["identity.account.id"],
            name=op.f("fk_platform_administrator_account_id_account"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platform_administrator")),
        schema="identity",
    )
    op.create_index(
        "uq_platform_administrator_open_grant",
        "platform_administrator",
        ["account_id"],
        unique=True,
        schema="identity",
        postgresql_where=sa.text("valid_until IS NULL"),
    )
    op.create_table(
        "refresh_token",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("family_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "issued_at < expires_at AND expires_at <= family_expires_at",
            name=op.f("ck_refresh_token_valid_period"),
        ),
        sa.CheckConstraint(
            "octet_length(token_hash) = 32", name=op.f("ck_refresh_token_token_hash_is_sha256")
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["identity.account.id"],
            name=op.f("fk_refresh_token_account_id_account"),
        ),
        sa.ForeignKeyConstraint(
            ["family_id"],
            ["identity.refresh_token.id"],
            name="fk_refresh_token_family_id_refresh_token",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_token")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_token_token_hash")),
        schema="identity",
    )
    op.create_index(
        "ix_refresh_token_family_id",
        "refresh_token",
        ["family_id"],
        unique=False,
        schema="identity",
    )


def _communities() -> None:
    op.create_table(
        "community",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("nit", sa.String(length=20), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("address", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "address = btrim(address) AND address <> ''",
            name=op.f("ck_community_address_not_blank"),
        ),
        sa.CheckConstraint(
            "city = btrim(city) AND city <> ''", name=op.f("ck_community_city_not_blank")
        ),
        sa.CheckConstraint(
            "name = btrim(name) AND name <> ''", name=op.f("ck_community_name_not_blank")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_community")),
        sa.UniqueConstraint("nit", name=op.f("uq_community_nit")),
        schema="communities",
    )
    op.create_table(
        "community_rules",
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("unit_with_outstanding_items_may_vote", sa.Boolean(), nullable=False),
        sa.Column("max_proxies_per_person", sa.SmallInteger(), nullable=False),
        sa.Column("min_notice_days", sa.SmallInteger(), nullable=False),
        sa.Column("temporary_pass_days", sa.SmallInteger(), nullable=False),
        sa.Column("tenant_may_enter_lottery", sa.Boolean(), nullable=False),
        sa.Column("max_people_per_tenant", sa.SmallInteger(), nullable=False),
        sa.Column("max_tenants_per_unit", sa.SmallInteger(), server_default="2", nullable=False),
        sa.Column("lottery_frequency", sa.String(length=20), nullable=False),
        sa.Column(
            "coefficient_tolerance",
            sa.Numeric(precision=4, scale=3),
            server_default="0.050",
            nullable=False,
        ),
        sa.CheckConstraint(
            "lottery_frequency IN ('quarterly', 'semiannual', 'yearly')",
            name=op.f("ck_community_rules_lottery_frequency_allowed"),
        ),
        sa.CheckConstraint(
            "coefficient_tolerance BETWEEN 0 AND 1",
            name=op.f("ck_community_rules_coefficient_tolerance_range"),
        ),
        sa.CheckConstraint(
            "max_people_per_tenant BETWEEN 0 AND 4",
            name=op.f("ck_community_rules_max_people_per_tenant_range"),
        ),
        sa.CheckConstraint(
            "max_proxies_per_person BETWEEN 0 AND 5",
            name=op.f("ck_community_rules_max_proxies_per_person_range"),
        ),
        sa.CheckConstraint(
            "max_tenants_per_unit BETWEEN 1 AND 6",
            name=op.f("ck_community_rules_max_tenants_per_unit_range"),
        ),
        sa.CheckConstraint(
            "min_notice_days BETWEEN 15 AND 60",
            name=op.f("ck_community_rules_min_notice_days_range"),
        ),
        sa.CheckConstraint(
            "temporary_pass_days BETWEEN 1 AND 2",
            name=op.f("ck_community_rules_temporary_pass_days_range"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id"],
            ["communities.community.id"],
            name=op.f("fk_community_rules_community_id_community"),
        ),
        sa.PrimaryKeyConstraint("community_id", name=op.f("pk_community_rules")),
        schema="communities",
    )
    op.create_table(
        "rule_change",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("rule", sa.String(length=64), nullable=False),
        sa.Column("previous_value", sa.String(length=20), nullable=False),
        sa.Column("new_value", sa.String(length=20), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "rule IN ('unit_with_outstanding_items_may_vote', 'max_proxies_per_person', "
            "'min_notice_days', 'temporary_pass_days', 'tenant_may_enter_lottery', "
            "'max_people_per_tenant', 'max_tenants_per_unit', 'lottery_frequency', "
            "'coefficient_tolerance')",
            name=op.f("ck_rule_change_rule_known"),
        ),
        sa.CheckConstraint(
            "previous_value <> new_value", name=op.f("ck_rule_change_value_changed")
        ),
        sa.ForeignKeyConstraint(
            ["community_id"],
            ["communities.community.id"],
            name=op.f("fk_rule_change_community_id_community"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_change")),
        schema="communities",
    )
    op.create_index(
        "ix_rule_change_community_id_changed_at",
        "rule_change",
        ["community_id", "changed_at"],
        unique=False,
        schema="communities",
    )
    op.create_table(
        "unit",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("tower", sa.String(length=50), nullable=False),
        sa.Column("number", sa.String(length=50), nullable=False),
        sa.Column("coefficient", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "number = btrim(number) AND number <> ''", name=op.f("ck_unit_number_not_blank")
        ),
        sa.CheckConstraint(
            "coefficient > 0 AND coefficient <= 100", name=op.f("ck_unit_coefficient_range")
        ),
        sa.CheckConstraint("tower = btrim(tower)", name=op.f("ck_unit_tower_trimmed")),
        sa.ForeignKeyConstraint(
            ["community_id"],
            ["communities.community.id"],
            name=op.f("fk_unit_community_id_community"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_unit")),
        sa.UniqueConstraint("community_id", "id", name="uq_unit_community_id_id"),
        sa.UniqueConstraint(
            "community_id", "tower", "number", name="uq_unit_community_tower_number"
        ),
        schema="communities",
    )
    op.create_table(
        "coefficient_change",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("previous_coefficient", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("new_coefficient", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "new_coefficient > 0 AND new_coefficient <= 100",
            name=op.f("ck_coefficient_change_new_coefficient_range"),
        ),
        sa.CheckConstraint(
            "previous_coefficient <> new_coefficient",
            name=op.f("ck_coefficient_change_coefficient_changed"),
        ),
        sa.CheckConstraint(
            "previous_coefficient > 0 AND previous_coefficient <= 100",
            name=op.f("ck_coefficient_change_previous_coefficient_range"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "unit_id"],
            ["communities.unit.community_id", "communities.unit.id"],
            name="fk_coefficient_change_community_id_unit",
        ),
        sa.ForeignKeyConstraint(
            ["community_id"],
            ["communities.community.id"],
            name=op.f("fk_coefficient_change_community_id_community"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coefficient_change")),
        schema="communities",
    )
    op.create_index(
        "ix_coefficient_change_community_id_unit_id",
        "coefficient_change",
        ["community_id", "unit_id"],
        unique=False,
        schema="communities",
    )


def _residents() -> None:
    op.create_table(
        "person",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("document_type", sa.String(length=3), nullable=True),
        sa.Column("document_number", sa.String(length=20), nullable=True),
        sa.Column("is_minor", sa.Boolean(), nullable=False),
        sa.Column("invited_email", sa.String(length=254), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "document_number ~ '^[A-Z0-9]{3,20}$'",
            name=op.f("ck_person_document_number_format"),
        ),
        sa.CheckConstraint(
            "document_type IN ('CC', 'CE', 'TI', 'PA', 'PPT')",
            name=op.f("ck_person_document_type_known"),
        ),
        sa.CheckConstraint(
            "full_name = btrim(full_name) AND full_name <> ''",
            name=op.f("ck_person_full_name_not_blank"),
        ),
        sa.CheckConstraint(
            "(document_type IS NULL) = (document_number IS NULL)",
            name=op.f("ck_person_document_complete"),
        ),
        sa.CheckConstraint(
            "NOT is_minor OR (account_id IS NULL AND invited_email IS NULL)",
            name=op.f("ck_person_minor_has_no_account"),
        ),
        sa.CheckConstraint(
            "invited_email = lower(btrim(invited_email))",
            name=op.f("ck_person_invited_email_normalized"),
        ),
        sa.CheckConstraint(
            "is_minor OR account_id IS NOT NULL OR invited_email IS NOT NULL",
            name=op.f("ck_person_adult_reachable"),
        ),
        sa.CheckConstraint(
            "is_minor OR document_number IS NOT NULL", name=op.f("ck_person_adult_has_document")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_person")),
        sa.UniqueConstraint("community_id", "account_id", name="uq_person_community_account"),
        sa.UniqueConstraint(
            "community_id",
            "document_type",
            "document_number",
            name="uq_person_community_document",
        ),
        sa.UniqueConstraint("community_id", "id", name="uq_person_community_id_id"),
        schema="residents",
    )
    op.create_table(
        "person_unit",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("slot", sa.SmallInteger(), nullable=False),
        sa.Column("sponsor_person_id", sa.Uuid(), nullable=True),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ending_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        postgresql.ExcludeConstraint(
            (sa.column("community_id"), "="),
            (sa.column("unit_id"), "="),
            (sa.column("kind"), "="),
            (sa.column("slot"), "="),
            (sa.text("tstzrange(valid_from, valid_until)"), "&&"),
            using="gist",
            name="ex_person_unit_slot",
            deferrable=True,
            initially="IMMEDIATE",
        ),
        postgresql.ExcludeConstraint(
            (sa.column("community_id"), "="),
            (sa.column("unit_id"), "="),
            (sa.column("person_id"), "="),
            (sa.column("kind"), "="),
            (sa.text("tstzrange(valid_from, valid_until)"), "&&"),
            using="gist",
            name="ex_person_unit_person_kind",
            deferrable=True,
            initially="IMMEDIATE",
        ),
        sa.CheckConstraint(
            "(kind = 'household') = (sponsor_person_id IS NOT NULL)",
            name=op.f("ck_person_unit_sponsor_household_only"),
        ),
        sa.CheckConstraint(
            "(kind = 'owner' AND slot BETWEEN 1 AND 2) "
            "OR (kind = 'household' AND slot BETWEEN 1 AND 4) "
            "OR (kind = 'tenant' AND slot BETWEEN 1 AND 6)",
            name=op.f("ck_person_unit_slot_range"),
        ),
        sa.CheckConstraint(
            "kind <> 'tenant' OR valid_until IS NOT NULL",
            name=op.f("ck_person_unit_tenancy_has_end"),
        ),
        sa.CheckConstraint(
            "kind = 'tenant' OR ending_confirmed_at IS NULL",
            name=op.f("ck_person_unit_renewal_mark_tenancy_only"),
        ),
        sa.CheckConstraint(
            "kind IN ('owner', 'tenant', 'household')", name=op.f("ck_person_unit_kind_known")
        ),
        sa.CheckConstraint(
            "valid_until IS NULL OR valid_until >= valid_from",
            name=op.f("ck_person_unit_valid_range"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "person_id"],
            ["residents.person.community_id", "residents.person.id"],
            name="fk_person_unit_person",
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "sponsor_person_id"],
            ["residents.person.community_id", "residents.person.id"],
            name="fk_person_unit_sponsor",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_person_unit")),
        sa.UniqueConstraint("community_id", "id", name="uq_person_unit_community_id_id"),
        schema="residents",
    )
    op.create_index(
        "ix_person_unit_community_id_person_id",
        "person_unit",
        ["community_id", "person_id"],
        unique=False,
        schema="residents",
    )
    op.create_index(
        "ix_person_unit_community_id_unit_id",
        "person_unit",
        ["community_id", "unit_id"],
        unique=False,
        schema="residents",
    )
    op.create_table(
        "change_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("by_account", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=True),
        sa.Column("relation_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=10), nullable=True),
        sa.Column("previous_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("new_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("previous_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("new_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(action = 'person_registered') = (relation_id IS NULL)",
            name=op.f("ck_change_log_relation_named"),
        ),
        sa.CheckConstraint(
            "action IN ('person_registered', 'relation_started', 'relation_closed', "
            "'relation_cancelled', 'lease_end_changed', 'lease_not_renewing', "
            "'lease_dates_changed')",
            name=op.f("ck_change_log_action_known"),
        ),
        sa.CheckConstraint(
            "kind IS NULL OR kind IN ('owner', 'tenant', 'household')",
            name=op.f("ck_change_log_kind_known"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "person_id"],
            ["residents.person.community_id", "residents.person.id"],
            name="fk_change_log_person",
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "relation_id"],
            ["residents.person_unit.community_id", "residents.person_unit.id"],
            name="fk_change_log_relation",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_change_log")),
        schema="residents",
    )
    op.create_index(
        "ix_change_log_community_id_at",
        "change_log",
        ["community_id", "at"],
        unique=False,
        schema="residents",
    )


def _notifications() -> None:
    op.create_table(
        "notification",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "btrim(body) <> '' AND char_length(body) <= 10000",
            name=op.f("ck_notification_body_length"),
        ),
        sa.CheckConstraint(
            "btrim(subject) <> '' AND char_length(subject) <= 200",
            name=op.f("ck_notification_subject_length"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notification")),
        sa.UniqueConstraint("community_id", "id", name="uq_notification_community_id_id"),
        schema="notifications",
    )
    # Global: one row per provider, no `community_id` and no row-level security (approved
    # 2026-11-22).
    op.create_table(
        "send_slot",
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("next_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "provider = btrim(provider) AND provider <> ''",
            name=op.f("ck_send_slot_provider_not_blank"),
        ),
        sa.PrimaryKeyConstraint("provider", name=op.f("pk_send_slot")),
        schema="notifications",
    )
