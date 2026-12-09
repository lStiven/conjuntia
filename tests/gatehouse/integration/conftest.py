"""DynamoDB Local for the gate log: a fresh table per test, never real AWS (when
`DYNAMODB_ENDPOINT_URL` is unset the dev container's `http://dynamodb:8000` is used)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.database import create_dynamodb_client
from mi_conjunto.gatehouse.api import (
    SHIP_GATE_EVENT,
    DynamoDbGateLog,
    create_gate_log_table,
    gate_event_handler,
)
from mi_conjunto.settings import NotificationSettings
from mi_conjunto.shared.adapters.job_queue import PostgresJobExecutor, PostgresJobQueue
from mi_conjunto.shared.api import ManualClock
from mi_conjunto.shared.application.run_jobs import RunJobs

if TYPE_CHECKING:
    from types_boto3_dynamodb.client import DynamoDBClient

LOCAL_ENDPOINT = "http://dynamodb:8000"


@pytest.fixture(scope="session")
def dynamodb() -> DynamoDBClient:
    settings = NotificationSettings()
    return create_dynamodb_client(
        settings.model_copy(
            update={
                "dynamodb_endpoint_url": settings.dynamodb_endpoint_url or LOCAL_ENDPOINT,
                "aws_access_key_id": settings.aws_access_key_id or SecretStr("local"),
                "aws_secret_access_key": settings.aws_secret_access_key or SecretStr("local"),
            }
        )
    )


@pytest.fixture
def gate_log(dynamodb: DynamoDBClient, client: TestClient) -> Iterator[DynamoDbGateLog]:
    """The store the app reads its movements from (`app.state.gate_log`)."""
    table = f"test_gate_log_{uuid4().hex}"
    create_gate_log_table(dynamodb, table)
    store = DynamoDbGateLog(dynamodb, table)
    client.app.state.gate_log = store  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
    yield store
    dynamodb.delete_table(TableName=table)


@pytest.fixture
def ship_log(
    worker_engine: Engine,
    session_factory: sessionmaker[Session],
    clock: ManualClock,
    gate_log: DynamoDbGateLog,
) -> Callable[[], None]:
    """Runs the queued jobs, as the cron's call would: the pending gate log reaches DynamoDB."""
    runner = RunJobs(
        PostgresJobQueue(worker_engine),
        PostgresJobExecutor(
            session_factory, {SHIP_GATE_EVENT: gate_event_handler(gate_log, clock)}
        ),
        clock,
        elapsed=lambda: 0.0,
        jitter=lambda: 0.0,
    )

    def run() -> None:
        runner(budget_seconds=1)

    return run
