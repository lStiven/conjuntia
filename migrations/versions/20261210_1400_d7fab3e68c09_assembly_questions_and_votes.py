"""assembly questions and votes

Revision ID: d7fab3e68c09
Revises: c6e9a2d57fb8
Create Date: 2026-12-10 14:00:00.000000

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step. Four new tables.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d7fab3e68c09"
down_revision: str | Sequence[str] | None = "c6e9a2d57fb8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXT = "NULLIF(current_setting('app.community_id', true), '')::uuid"
POLICY = f"community_id = {CONTEXT}"  # the approved `community_isolation` expression
OPTION_KNOWN = "option IN ('yes', 'no', 'blank')"


def upgrade() -> None:
    op.create_table(
        "question",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("assembly_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.String(length=1000), nullable=False),
        sa.Column("majority", sa.String(length=9), nullable=False),
        sa.Column("ballot", sa.String(length=6), nullable=False),
        sa.Column("status", sa.String(length=6), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("quorum_coefficient", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.CheckConstraint(
            "text = btrim(text) AND char_length(text) BETWEEN 1 AND 1000",
            name=op.f("ck_question_text_clean"),
        ),
        sa.CheckConstraint(
            "majority IN ('simple', 'qualified')", name=op.f("ck_question_majority_known")
        ),
        sa.CheckConstraint("ballot IN ('open', 'secret')", name=op.f("ck_question_ballot_known")),
        sa.CheckConstraint(
            "status IN ('draft', 'open', 'closed')", name=op.f("ck_question_status_known")
        ),
        sa.CheckConstraint(
            "status = 'draft' OR (opened_at IS NOT NULL AND quorum_coefficient IS NOT NULL)",
            name=op.f("ck_question_started_has_its_quorum"),
        ),
        sa.CheckConstraint(
            "(status = 'closed') = (closed_at IS NOT NULL)",
            name=op.f("ck_question_closed_has_its_end"),
        ),
        sa.ForeignKeyConstraint(
            ["community_id", "assembly_id"],
            ["assemblies.assembly.community_id", "assemblies.assembly.id"],
            name="fk_question_community_id_assembly",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_question")),
        sa.UniqueConstraint("community_id", "id", name="uq_question_community_id_id"),
        sa.UniqueConstraint(
            "community_id",
            "assembly_id",
            "position",
            name="uq_question_community_assembly_position",
        ),
        schema="assemblies",
    )
    op.create_index(
        "uq_question_open",
        "question",
        ["community_id", "assembly_id"],
        unique=True,
        schema="assemblies",
        postgresql_where=sa.text("status = 'open'"),
    )
    op.create_table(
        "vote",
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("representative_person", sa.Uuid(), nullable=False),
        sa.Column("option", sa.String(length=5), nullable=False),
        sa.CheckConstraint(OPTION_KNOWN, name=op.f("ck_vote_option_known")),
        sa.ForeignKeyConstraint(
            ["community_id", "question_id"],
            ["assemblies.question.community_id", "assemblies.question.id"],
            name="fk_vote_community_id_question",
        ),
        sa.PrimaryKeyConstraint("community_id", "question_id", "unit_id", name=op.f("pk_vote")),
        schema="assemblies",
    )
    op.create_table(
        "participation",
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("representative_person", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["community_id", "question_id"],
            ["assemblies.question.community_id", "assemblies.question.id"],
            name="fk_participation_community_id_question",
        ),
        sa.PrimaryKeyConstraint(
            "community_id", "question_id", "unit_id", name=op.f("pk_participation")
        ),
        schema="assemblies",
    )
    op.create_table(
        "tally",
        sa.Column("community_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("option", sa.String(length=5), nullable=False),
        sa.Column("votes", sa.Integer(), nullable=False),
        sa.Column("coefficient", sa.Numeric(precision=12, scale=6), nullable=False),
        sa.CheckConstraint(OPTION_KNOWN, name=op.f("ck_tally_option_known")),
        sa.CheckConstraint("votes >= 0 AND coefficient >= 0", name=op.f("ck_tally_not_negative")),
        sa.ForeignKeyConstraint(
            ["community_id", "question_id"],
            ["assemblies.question.community_id", "assemblies.question.id"],
            name="fk_tally_community_id_question",
        ),
        sa.PrimaryKeyConstraint("community_id", "question_id", "option", name=op.f("pk_tally")),
        schema="assemblies",
    )
    for table in ("question", "vote", "participation", "tally"):
        full = f"assemblies.{table}"
        op.execute(f"ALTER TABLE {full} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {full} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY community_isolation ON {full} USING ({POLICY}) WITH CHECK ({POLICY})"
        )
    # A vote and a participation are written once; a question only moves along (its status and
    # the instants and quorum that go with it); a tally only counts up. Nothing is deleted.
    _restrict("question", "UPDATE, DELETE", "status, opened_at, closed_at, quorum_coefficient")
    _restrict("vote", "UPDATE, DELETE", None)
    _restrict("participation", "UPDATE, DELETE", None)
    _restrict("tally", "UPDATE, DELETE", "votes, coefficient")


def _restrict(table: str, revoked: str, give_back: str | None) -> None:
    back = (
        f"EXECUTE format('GRANT UPDATE ({give_back}) ON assemblies.{table} TO %I', grantee_role);"
        if give_back
        else ""
    )
    op.execute(
        f"""
        DO $revoke$
        DECLARE
            grantee_role text;
        BEGIN
            FOR grantee_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'assemblies' AND table_name = '{table}'
                      AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE {revoked} ON assemblies.{table} FROM %I', grantee_role);
                {back}
            END LOOP;
        END
        $revoke$
        """
    )


def downgrade() -> None:
    for table in ("tally", "participation", "vote", "question"):
        op.drop_table(table, schema="assemblies")
