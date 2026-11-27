"""refresh_token.family_id references the family's first token

Revision ID: c7cdc21e364a
Revises: aedfa880438f
Create Date: 2026-11-23 22:30:00.000000

Every change of a session locks its first token, whose id is the family's. This foreign key
makes PostgreSQL hold that: a token whose family has no first token cannot be written, so no
future caller can create a family the lock would not serialize. A first token references
itself, which PostgreSQL checks at the end of the statement. Deleting a whole family in one
statement (the planned clean-up) satisfies it too. Compatible with the previous code, which
already writes the first token with id == family_id.

Must stay compatible with the previous version of the code (root CLAUDE.md):
add before you remove, and never rename in a single step.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c7cdc21e364a"
down_revision: str | Sequence[str] | None = "aedfa880438f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_foreign_key(
        "fk_refresh_token_family_id_refresh_token",
        "refresh_token",
        "refresh_token",
        ["family_id"],
        ["id"],
        source_schema="identity",
        referent_schema="identity",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_refresh_token_family_id_refresh_token",
        "refresh_token",
        schema="identity",
        type_="foreignkey",
    )
