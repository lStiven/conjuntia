"""Engine, sessions and the list of every module's tables.

Part of the composition root, like main.py: it is the only place that knows the
adapters of every module. Alembic and the tests read METADATA from here.
"""

from __future__ import annotations

from typing import Final

from sqlalchemy import URL, Engine, MetaData, create_engine
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.tables import metadata as communities
from mi_conjunto.identity.adapters.tables import metadata as identity
from mi_conjunto.settings import DatabaseSettings

# One MetaData per module, each in its own Postgres schema. Add a module here when
# it gets its first table.
METADATA: Final[tuple[MetaData, ...]] = (identity, communities)


def create_db_engine(url: URL | None = None) -> Engine:
    return create_engine(url or DatabaseSettings().sqlalchemy_url(), pool_pre_ping=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)
