"""Notification fixtures: DynamoDB Local for the delivery log, and the queue wired to send email.

The delivery log is a fresh table per test, on DynamoDB Local only: when
`DYNAMODB_ENDPOINT_URL` is unset the dev container's `http://dynamodb:8000` is used, never
real AWS.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.database import create_dynamodb_client
from mi_conjunto.notifications.adapters.dynamodb_delivery_log import (
    DynamoDbDeliveryLog,
    create_delivery_log_table,
)
from mi_conjunto.notifications.adapters.postgres_send_slots import PostgresSendSlots
from mi_conjunto.notifications.api import SEND_EMAIL, SendEmailHandler, notify
from mi_conjunto.notifications.application.send_email import DeliveryLog, EmailProvider
from mi_conjunto.notifications.domain.send_rate import SendRate
from mi_conjunto.residents.adapters.postgres_repositories import PostgresPersonRepository
from mi_conjunto.residents.api import PersonId, account_of
from mi_conjunto.residents.domain.person import Document, DocumentType, Person
from mi_conjunto.settings import NotificationSettings
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.adapters.job_queue import PostgresJobExecutor, PostgresJobQueue
from mi_conjunto.shared.api import ManualClock
from mi_conjunto.shared.application.run_jobs import RunJobs

if TYPE_CHECKING:
    from types_boto3_dynamodb.client import DynamoDBClient

LOCAL_ENDPOINT = "http://dynamodb:8000"


@pytest.fixture
def clock() -> ManualClock:
    """Starts at the real time, still moved by hand. DynamoDB Local really applies the TTL:
    with the suite's fixed start (March 2026) every item would expire 90 days later, already in
    the past, and vanish from the log at a random moment of the test."""
    return ManualClock(datetime.now(UTC))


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
def delivery_log(dynamodb: DynamoDBClient) -> Iterator[DynamoDbDeliveryLog]:
    table = f"test_delivery_log_{uuid4().hex}"
    create_delivery_log_table(dynamodb, table)
    yield DynamoDbDeliveryLog(dynamodb, table)
    dynamodb.delete_table(TableName=table)


@pytest.fixture
def send_slots(session_factory: sessionmaker[Session]) -> PostgresSendSlots:
    return PostgresSendSlots(session_factory)


def make_handler(
    *,
    provider: EmailProvider,
    log: DeliveryLog,
    slots: PostgresSendSlots,
    clock: ManualClock,
    per_second: int = 1000,
) -> SendEmailHandler:
    """`pause` moves the test clock instead of sleeping."""
    return SendEmailHandler(
        provider=provider,
        rate=SendRate(per_second),
        slots=slots,
        log=log,
        clock=clock,
        pause=clock.advance,
    )


@pytest.fixture
def make_runner(
    worker_engine: Engine, session_factory: sessionmaker[Session], clock: ManualClock
) -> Callable[[SendEmailHandler], RunJobs]:
    def make(handler: SendEmailHandler) -> RunJobs:
        return RunJobs(
            PostgresJobQueue(worker_engine),
            PostgresJobExecutor(session_factory, {SEND_EMAIL: handler}),
            clock,
            elapsed=lambda: 0.0,  # no time budget: run until nothing is due
            jitter=lambda: 0.0,
        )

    return make


@pytest.fixture
def send_notification(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> Callable[..., UUID]:
    def send(community_id: UUID, recipients: list[UUID], subject: str = "Convocatoria") -> UUID:
        with session_factory() as session:
            set_community_context(session, community_id)
            notification_id = notify(
                session,
                clock,
                community_id=community_id,
                recipients=recipients,
                subject=subject,
                body="Asamblea ordinaria el sábado a las 9.",
            )
            session.commit()
        return notification_id

    return send


@pytest.fixture
def open_resident(
    open_account: Callable[..., UUID], session_factory: sessionmaker[Session]
) -> Callable[..., UUID]:
    """A person of the community linked to a fresh account (the recipient of a notification);
    returns the person's id. `account_of(person)` finds the account again."""

    def open_(community_id: UUID, email: str = "ana@example.com") -> UUID:
        account = open_account(email)
        person = Person(
            id=PersonId(uuid4()),
            community_id=CommunityId(community_id),
            full_name="Ana Gómez",
            document=Document(DocumentType.CC, str(uuid4().int)[:10]),
            is_minor=False,
            invited_email=None,
            created_at=datetime.now(UTC),
            account_id=account,
        )
        with session_factory.begin() as session:
            set_community_context(session, community_id)
            assert PostgresPersonRepository(session).add(person)
        return person.id

    return open_


def account_of_person(
    session_factory: sessionmaker[Session], community_id: UUID, person_id: UUID
) -> UUID:
    with session_factory() as session:
        set_community_context(session, community_id)
        account = account_of(session, CommunityId(community_id), PersonId(person_id))
    assert account is not None
    return account


def jobs_of(session_factory: sessionmaker[Session], community_id: UUID) -> list[dict[str, object]]:
    with session_factory() as session:
        set_community_context(session, community_id)
        rows = session.execute(
            text(
                "SELECT id, status, attempts, last_error, payload->>'person_id' AS person_id "
                "FROM shared.job WHERE community_id = :c ORDER BY run_after"
            ),
            {"c": community_id},
        ).all()
    return [dict(row._mapping) for row in rows]


def drain(runner: RunJobs, clock: ManualClock, rounds: int = 10) -> None:
    """Run, then let every retry come due, until nothing is pending or `rounds` runs pass."""
    for _ in range(rounds):
        runner(budget_seconds=1)
        clock.advance(timedelta(minutes=31))
