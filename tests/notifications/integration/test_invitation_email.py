"""The invitation email, end to end: identity queues a global job, notifications sends it.

Against PostgreSQL as the application role, the job worker role, the simulated provider and
DynamoDB Local for the delivery log.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker
from tests.conftest import INVITATION_TOKENS, WEB_BASE_URL

from mi_conjunto.identity.api import INVITATION_EMAIL, AccountId, InvitationDirectory
from mi_conjunto.identity.domain.invitation import InvitationId
from mi_conjunto.notifications.adapters.dynamodb_delivery_log import DynamoDbDeliveryLog
from mi_conjunto.notifications.adapters.postgres_send_slots import PostgresSendSlots
from mi_conjunto.notifications.adapters.simulated_email import SimulatedEmailProvider
from mi_conjunto.notifications.api import SendInvitationHandler
from mi_conjunto.notifications.application.send_invitation import NO_OPEN_INVITATION, SUBJECT
from mi_conjunto.notifications.domain.notification import DeliveryResult
from mi_conjunto.notifications.domain.send_rate import SendRate
from mi_conjunto.shared.adapters.job_queue import (
    JobHandler,
    PostgresJobExecutor,
    PostgresJobQueue,
    enqueue_job,
)
from mi_conjunto.shared.api import ManualClock
from mi_conjunto.shared.application.run_jobs import RunJobs

if TYPE_CHECKING:
    from types_boto3_dynamodb.client import DynamoDBClient


def invite(client: TestClient, headers: dict[str, str], email: str = "bea@example.com") -> str:
    response = client.post(
        "/identity/invitations", json={"email": email, "full_name": "Bea Ruiz"}, headers=headers
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def make_handler(
    provider: SimulatedEmailProvider,
    log: DynamoDbDeliveryLog,
    slots: PostgresSendSlots,
    clock: ManualClock,
) -> SendInvitationHandler:
    return SendInvitationHandler(
        directory=InvitationDirectory(INVITATION_TOKENS, WEB_BASE_URL),
        provider=provider,
        rate=SendRate(1000),
        slots=slots,
        log=log,
        clock=clock,
        pause=clock.advance,
    )


def runner_for(
    handler: JobHandler,
    worker_engine: Engine,
    session_factory: sessionmaker[Session],
    clock: ManualClock,
) -> RunJobs:
    return RunJobs(
        PostgresJobQueue(worker_engine),
        PostgresJobExecutor(session_factory, {INVITATION_EMAIL: handler}),
        clock,
        elapsed=lambda: 0.0,
        jitter=lambda: 0.0,
    )


def test_the_invited_person_receives_the_link_once_and_it_is_logged(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    worker_engine: Engine,
    session_factory: sessionmaker[Session],
    send_slots: PostgresSendSlots,
    delivery_log: DynamoDbDeliveryLog,
    clock: ManualClock,
) -> None:
    open_account(administrator=True)
    invitation_id = invite(client, auth_headers())
    provider = SimulatedEmailProvider(per_second=10, now=clock.now)
    runner = runner_for(
        make_handler(provider, delivery_log, send_slots, clock),
        worker_engine,
        session_factory,
        clock,
    )

    report = runner(budget_seconds=1)
    again = runner(budget_seconds=1)  # nothing left: never sent twice

    assert (report.processed, report.failed, report.remaining) == (1, 0, 0)
    assert again.processed == 0
    [email] = provider.accepted()
    assert email.to == "bea@example.com"
    assert email.subject == SUBJECT
    token = INVITATION_TOKENS.issue(uuid_of(invitation_id))
    assert f"{WEB_BASE_URL}/activate#token={token}" in email.body
    assert "Bea Ruiz" in email.body
    [delivery] = delivery_log.of_invitation(uuid_of(invitation_id))
    assert delivery.result is DeliveryResult.SENT
    assert delivery.job_id == email.idempotency_key


def uuid_of(raw: str) -> InvitationId:
    return InvitationId(UUID(raw))


def test_the_delivery_log_never_holds_the_address_the_name_or_the_link(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    worker_engine: Engine,
    session_factory: sessionmaker[Session],
    send_slots: PostgresSendSlots,
    delivery_log: DynamoDbDeliveryLog,
    dynamodb: DynamoDBClient,
    clock: ManualClock,
) -> None:
    open_account(administrator=True)
    invitation_id = invite(client, auth_headers())
    provider = SimulatedEmailProvider(per_second=10, now=clock.now)
    runner_for(
        make_handler(provider, delivery_log, send_slots, clock),
        worker_engine,
        session_factory,
        clock,
    )(budget_seconds=1)

    items = dynamodb.scan(TableName=delivery_log.table)["Items"]  # a test may scan
    dump = str(items)
    assert invitation_id in dump
    for secret in ("bea@example.com", "Bea", "activate", "token"):
        assert secret not in dump
    assert not any("recipient" in item for item in items)  # the sparse index never lists it


def test_a_replaced_invitation_sends_nothing_and_the_job_fails_for_good(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    worker_engine: Engine,
    session_factory: sessionmaker[Session],
    send_slots: PostgresSendSlots,
    delivery_log: DynamoDbDeliveryLog,
    clock: ManualClock,
) -> None:
    open_account(administrator=True)
    headers = auth_headers()
    old = invite(client, headers)
    clock.advance(timedelta(milliseconds=1))
    new = invite(client, headers)
    provider = SimulatedEmailProvider(per_second=10, now=clock.now)

    report = runner_for(
        make_handler(provider, delivery_log, send_slots, clock),
        worker_engine,
        session_factory,
        clock,
    )(budget_seconds=1)

    assert (report.processed, report.failed) == (2, 1)  # the old one fails, the new one is sent
    [email] = provider.accepted()
    assert INVITATION_TOKENS.issue(uuid_of(new)) in email.body
    [rejected] = delivery_log.of_invitation(uuid_of(old))
    assert rejected.result is DeliveryResult.REJECTED
    with session_factory() as session:
        errors = (
            session.execute(text("SELECT last_error FROM shared.job WHERE status = 'failed'"))
            .scalars()
            .all()
        )
    assert errors == [f"PermanentJobError: {NO_OPEN_INVITATION}"]


def test_an_expired_invitation_sends_nothing(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    worker_engine: Engine,
    session_factory: sessionmaker[Session],
    send_slots: PostgresSendSlots,
    delivery_log: DynamoDbDeliveryLog,
    clock: ManualClock,
) -> None:
    open_account(administrator=True)
    invite(client, auth_headers())
    clock.advance(timedelta(hours=73))  # the cron was down for three days
    provider = SimulatedEmailProvider(per_second=10, now=clock.now)

    runner_for(
        make_handler(provider, delivery_log, send_slots, clock),
        worker_engine,
        session_factory,
        clock,
    )(budget_seconds=1)

    assert provider.accepted() == []


def test_a_job_with_a_malformed_payload_fails_for_good(
    worker_engine: Engine,
    session_factory: sessionmaker[Session],
    send_slots: PostgresSendSlots,
    delivery_log: DynamoDbDeliveryLog,
    clock: ManualClock,
) -> None:
    with session_factory() as session:
        enqueue_job(
            session,
            community_id=None,
            kind=INVITATION_EMAIL,
            payload={"invitation_id": "not-a-uuid", "extra": str(uuid4())},
            now=clock.now(),
        )
        session.commit()
    provider = SimulatedEmailProvider(per_second=10, now=clock.now)

    report = runner_for(
        make_handler(provider, delivery_log, send_slots, clock),
        worker_engine,
        session_factory,
        clock,
    )(budget_seconds=1)

    assert (report.processed, report.failed, report.remaining) == (1, 1, 0)
    assert provider.accepted() == []
