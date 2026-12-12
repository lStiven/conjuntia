"""residents role changes

Revision ID: a1d4f7c92b50
Revises: f9b2d5a83e11
Create Date: 2026-12-12 10:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. One new append-only table, one
column of `residents.role` that may now be updated, and a trigger that keeps the system roles
immutable. The previous code never updates a role, so it keeps working.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a1d4f7c92b50"
down_revision: str | Sequence[str] | None = "f9b2d5a83e11"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression
CATALOGUE = (
    "'community.configure', 'units.manage', 'events.convene', 'reservations.approve', "
    "'service_requests.handle', 'gatehouse.operate'"
)


def _for_each_grantee(table: str, statement: str) -> str:
    """Runs `statement` (with `%I` for the role) for every grantee of the table but its owner:
    no role name is known here."""
    schema, name = table.split(".")
    return f"""
        DO $grants$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = '{schema}' AND table_name = '{name}'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('{statement}', grantee_role);
            END LOOP;
        END
        $grants$
        """


def upgrade() -> None:
    op.create_table(
        "role_change",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("previous_permissions", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("new_permissions", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "cardinality(previous_permissions) >= 1 "
            f"AND previous_permissions <@ ARRAY[{CATALOGUE}]::text[] "
            "AND cardinality(new_permissions) >= 1 "
            f"AND new_permissions <@ ARRAY[{CATALOGUE}]::text[]",
            name=op.f("ck_role_change_permissions_in_catalogue"),
        ),
        sa.CheckConstraint(
            "previous_permissions <> new_permissions",
            name=op.f("ck_role_change_permissions_changed"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "role_id"],
            ["residents.role.community_id", "residents.role.id"],
            name="fk_role_change_role",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role_change")),
        schema="residents",
    )
    op.create_index(
        "ix_role_change_community_id_role_id",
        "role_change",
        ["community_id", "role_id"],
        unique=False,
        schema="residents",
    )
    op.execute("ALTER TABLE residents.role_change ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE residents.role_change FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY community_isolation ON residents.role_change "
        f"USING ({POLICY}) WITH CHECK ({POLICY})"
    )
    # Append-only: only the owner may change or delete what was recorded.
    op.execute(
        _for_each_grantee(
            "residents.role_change", "REVOKE UPDATE, DELETE ON residents.role_change FROM %I"
        )
    )
    # An edit changes only `permissions`; the name, the community and `system` stay as created.
    op.execute(
        _for_each_grantee("residents.role", "GRANT UPDATE (permissions) ON residents.role TO %I")
    )
    # A system role is never edited, whatever the application does.
    op.execute(
        """
        CREATE FUNCTION residents.refuse_system_role_update() RETURNS trigger
        LANGUAGE plpgsql AS $function$
        BEGIN
            RAISE EXCEPTION 'A system role is immutable' USING ERRCODE = '23514';
        END
        $function$
        """
    )
    op.execute(
        "CREATE TRIGGER system_role_is_immutable BEFORE UPDATE ON residents.role "
        "FOR EACH ROW WHEN (OLD.system) EXECUTE FUNCTION residents.refuse_system_role_update()"
    )


def downgrade() -> None:
    # The history is never erased: refuse while a role has been edited. The table forces
    # row-level security, which hides every row from a context-less owner that cannot bypass it:
    # `off` makes such an owner fail loudly instead of counting zero. The lock is held until the
    # table is dropped, so a writer either committed before the count or fails afterwards.
    connection = op.get_bind()
    connection.execute(sa.text("SET LOCAL row_security = off"))
    connection.execute(sa.text("LOCK TABLE residents.role_change IN SHARE ROW EXCLUSIVE MODE"))
    edits = connection.execute(sa.text("SELECT count(*) FROM residents.role_change")).scalar_one()
    if edits:
        raise RuntimeError(
            f"residents.role_change holds {edits} edits of roles; dropping it would erase them"
        )
    op.execute("DROP TRIGGER system_role_is_immutable ON residents.role")
    op.execute("DROP FUNCTION residents.refuse_system_role_update()")
    op.execute(
        _for_each_grantee("residents.role", "REVOKE UPDATE (permissions) ON residents.role FROM %I")
    )
    op.drop_index(
        "ix_role_change_community_id_role_id", table_name="role_change", schema="residents"
    )
    op.drop_table("role_change", schema="residents")
