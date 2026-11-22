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
from mi_conjunto.shared.api import install_community_context

METADATA: Final[tuple[MetaData, ...]] = (identity, communities)


def create_db_engine(url: URL | None = None) -> Engine:
    return create_engine(url or DatabaseSettings().sqlalchemy_url(), pool_pre_ping=True)


def create_app_db_engine(url: URL | None = None) -> Engine:
    """Engine for requests: the application role, which is subject to row-level security."""
    return create_db_engine(url or DatabaseSettings().sqlalchemy_app_url())


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    factory = sessionmaker(engine, expire_on_commit=False)
    install_community_context(factory)
    return factory
