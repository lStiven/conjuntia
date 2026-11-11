"""Constraint naming convention shared by every module's tables.

With explicit names, Alembic can drop or alter a constraint in a later
migration, and an IntegrityError names the rule that was broken. It is a plain
dict on purpose, so importing it does not pull SQLAlchemy into anyone's domain.
"""

from __future__ import annotations

from typing import Final

NAMING_CONVENTION: Final[dict[str, str]] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
