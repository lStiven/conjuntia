"""Engine, sessions and the list of every module's tables.

Part of the composition root, like main.py: it is the only place that knows the
adapters of every module. Alembic and the tests read METADATA from here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

import boto3
from botocore.config import Config
from sqlalchemy import URL, Engine, MetaData, create_engine
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.account_status.adapters.tables import metadata as account_status
from mi_conjunto.assemblies.adapters.tables import metadata as assemblies
from mi_conjunto.communities.adapters.tables import metadata as communities
from mi_conjunto.gatehouse.adapters.tables import metadata as gatehouse
from mi_conjunto.identity.adapters.tables import metadata as identity
from mi_conjunto.notifications.adapters.tables import metadata as notifications
from mi_conjunto.residents.adapters.tables import metadata as residents
from mi_conjunto.settings import DatabaseSettings, NotificationSettings
from mi_conjunto.shared.adapters.tables import metadata as shared
from mi_conjunto.shared.api import install_community_context

if TYPE_CHECKING:
    from types_boto3_dynamodb.client import DynamoDBClient

METADATA: Final[tuple[MetaData, ...]] = (
    shared,
    identity,
    communities,
    residents,
    account_status,
    notifications,
    gatehouse,
    assemblies,
)

# Every DynamoDB call has its own timeouts, so a job never hangs on it (shared/CLAUDE.md).
DYNAMODB_CONFIG: Final = Config(
    connect_timeout=3, read_timeout=5, retries={"max_attempts": 2, "mode": "standard"}
)


def create_db_engine(url: URL | None = None) -> Engine:
    """`hide_parameters` (approved 2026-11-22): a database error never quotes the values it was
    given, so a token, password or address in a parameter never reaches a log or a traceback."""
    return create_engine(
        url or DatabaseSettings().sqlalchemy_url(), pool_pre_ping=True, hide_parameters=True
    )


def create_app_db_engine(url: URL | None = None) -> Engine:
    """Engine for requests: the application role, which is subject to row-level security."""
    return create_db_engine(url or DatabaseSettings().sqlalchemy_app_url())


def create_worker_db_engine(url: URL | None = None) -> Engine:
    """Engine for claiming jobs: the job worker role, limited to a few columns of shared.job."""
    return create_db_engine(url or DatabaseSettings().sqlalchemy_worker_url())


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    factory = sessionmaker(engine, expire_on_commit=False)
    install_community_context(factory)
    return factory


def create_dynamodb_client(settings: NotificationSettings | None = None) -> DynamoDBClient:
    """Client for the delivery log; DynamoDB Local when `DYNAMODB_ENDPOINT_URL` is set."""
    settings = settings or NotificationSettings()
    key_id, secret = settings.aws_access_key_id, settings.aws_secret_access_key
    return boto3.client(
        "dynamodb",
        endpoint_url=settings.dynamodb_endpoint_url,
        region_name=settings.aws_region,
        aws_access_key_id=key_id.get_secret_value() if key_id else None,
        aws_secret_access_key=secret.get_secret_value() if secret else None,
        config=DYNAMODB_CONFIG,
    )
