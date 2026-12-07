"""residents roles and role assignments

Revision ID: 31fd864b9b2c
Revises: a5fe8769fc3a
Create Date: 2026-12-07 18:39:15.994540

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "31fd864b9b2c"
down_revision: str | Sequence[str] | None = "a5fe8769fc3a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression
# Table -> privileges no role but the owner has on it: a role is created and never edited or
# deleted; an assignment is ended with `valid_until`, never deleted.
REVOKED = {"residents.role": "UPDATE, DELETE", "residents.role_assignment": "UPDATE, DELETE"}
# What stays: an assignment is ended, so only these two columns change; who it is for, which
# role and when it started are facts of the audit.
REGRANTED = {"residents.role_assignment": "UPDATE (valid_until, ended_by)"}


def upgrade() -> None:
    op.create_table(
        "role",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("permissions", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("system", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "cardinality(permissions) >= 1 AND permissions <@ ARRAY["
            "'community.configure', 'units.manage', 'events.convene', 'reservations.approve', "
            "'service_requests.handle', 'gatehouse.operate']::text[]",
            name=op.f("ck_role_permissions_in_catalogue"),
        ),
        sa.CheckConstraint(
            "name = btrim(name) AND name <> '' AND name !~ '\\s\\s'",
            name=op.f("ck_role_name_clean"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role")),
        sa.UniqueConstraint("community_id", "id", name="uq_role_community_id_id"),
        schema="residents",
    )
    op.create_index(
        "uq_role_community_name",
        "role",
        ["community_id", sa.literal_column("lower(name)")],
        unique=True,
        schema="residents",
    )
    op.create_table(
        "role_assignment",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("granted_by", sa.Uuid(), nullable=False),
        sa.Column("ended_by", sa.Uuid(), nullable=True),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        postgresql.ExcludeConstraint(
            (sa.column("community_id"), "="),
            (sa.column("person_id"), "="),
            (sa.column("role_id"), "="),
            (sa.text("tstzrange(valid_from, valid_until)"), "&&"),
            using="gist",
            name="ex_role_assignment_person_role",
        ),
        sa.CheckConstraint(
            "ended_by IS NULL OR valid_until IS NOT NULL",
            name=op.f("ck_role_assignment_ended_has_end"),
        ),
        sa.CheckConstraint(
            "valid_until IS NULL OR valid_until >= valid_from",
            name=op.f("ck_role_assignment_valid_range"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "person_id"],
            ["residents.person.community_id", "residents.person.id"],
            name="fk_role_assignment_person",
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "role_id"],
            ["residents.role.community_id", "residents.role.id"],
            name="fk_role_assignment_role",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role_assignment")),
        sa.UniqueConstraint("community_id", "id", name="uq_role_assignment_community_id_id"),
        schema="residents",
    )
    op.create_index(
        "ix_role_assignment_community_id_person_id",
        "role_assignment",
        ["community_id", "person_id"],
        unique=False,
        schema="residents",
    )
    op.create_index(
        "ix_role_assignment_community_id_role_id",
        "role_assignment",
        ["community_id", "role_id"],
        unique=False,
        schema="residents",
    )
    for table in REVOKED:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY community_isolation ON {table} USING ({POLICY}) WITH CHECK ({POLICY})"
        )
    for table, privileges in REVOKED.items():
        schema, name = table.split(".")
        columns = REGRANTED.get(table)
        regrant = (
            f"EXECUTE format('GRANT {columns} ON {table} TO %I', grantee_role);" if columns else ""
        )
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
                    {regrant}
                END LOOP;
            END
            $revoke$
            """
        )


def downgrade() -> None:
    op.drop_index(
        "ix_role_assignment_community_id_role_id", table_name="role_assignment", schema="residents"
    )
    op.drop_index(
        "ix_role_assignment_community_id_person_id",
        table_name="role_assignment",
        schema="residents",
    )
    op.drop_table("role_assignment", schema="residents")
    op.drop_index("uq_role_community_name", table_name="role", schema="residents")
    op.drop_table("role", schema="residents")
