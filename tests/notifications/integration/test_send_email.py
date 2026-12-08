"""Notify and send through the real queue, as the application role, with the simulated provider."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.notifications.integration.conftest import (
    account_of_person,
    drain,
    jobs_of,
    make_handler,
)

from mi_conjunto.identity.api import AccountId, active_account_email
from mi_conjunto.notifications.adapters.dynamodb_delivery_log import DynamoDbDeliveryLog
from mi_conjunto.notifications.adapters.postgres_send_slots import PostgresSendSlots
from mi_conjunto.notifications.adapters.simulated_email import SimulatedEmailProvider
from mi_conjunto.notifications.api import InvalidMessage, notify
from mi_conjunto.notifications.application.send_email import NO_ACTIVE_ACCOUNT
from mi_conjunto.notifications.domain.notification import DeliveryResult
from mi_conjunto.notifications.domain.send_rate import SendRate
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock
from mi_conjunto.shared.application.run_jobs import RunJobs

COMMUNITY = uuid4()


def disable(session_factory: sessionmaker[Session], account_id: UUID, clock: ManualClock) -> None:
    with session_factory.begin() as session:
        session.execute(
            text("UPDATE identity.account SET disabled_at = :at WHERE id = :id"),
            {"at": clock.now(), "id": account_id},
        )


def test_each_recipient_gets_the_email_once_in_order_and_it_is_logged(
    open_resident: Callable[..., UUID],
    send_notification: Callable[..., UUID],
    make_runner: Callable[..., RunJobs],
    send_slots: PostgresSendSlots,
    delivery_log: DynamoDbDeliveryLog,
    session_factory: sessionmaker[Session],
    clock: ManualClock,
) -> None:
    persons = [open_resident(COMMUNITY, f"vecino{n}@example.com") for n in range(3)]
    ordered = [persons[2], persons[0], persons[1]]  # e.g. unit order
    provider = SimulatedEmailProvider(per_second=10, now=clock.now)
    notification = send_notification(COMMUNITY, ordered)
    clock.advance(timedelta(milliseconds=1))  # recipients are queued 1 µs apart, in order

    runner = make_runner(
        make_handler(
            provider=provider, log=delivery_log, slots=send_slots, clock=clock, per_second=10
        )
    )
    report = runner(budget_seconds=1)

    assert (report.processed, report.failed, report.remaining) == (3, 0, 0)
    sent = provider.accepted()
    order = [f"vecino{n}@example.com" for n in (2, 0, 1)]
    assert [email.to for email in sent] == order
    assert {email.subject for email in sent} == {"Convocatoria"}
    # The rate limit spaced them; the clock only moved by the waits.
    assert [email.accepted_at for email in sent] == [
        sent[0].accepted_at + n * SendRate(10).interval for n in range(3)
    ]
    assert {job["status"] for job in jobs_of(session_factory, COMMUNITY)} == {"done"}
    log = delivery_log.of_notification(COMMUNITY, notification)
    assert sorted(d.person_id for d in log) == sorted(persons)
    assert {d.result for d in log} == {DeliveryResult.SENT}
    assert {email.idempotency_key for email in sent} == {d.job_id for d in log}


def test_a_disabled_account_is_rejected_for_good_and_logged(
    open_resident: Callable[..., UUID],
    send_notification: Callable[..., UUID],
    make_runner: Callable[..., RunJobs],
    send_slots: PostgresSendSlots,
    delivery_log: DynamoDbDeliveryLog,
    session_factory: sessionmaker[Session],
    clock: ManualClock,
) -> None:
    person = open_resident(COMMUNITY)
    disable(session_factory, account_of_person(session_factory, COMMUNITY, person), clock)
    provider = SimulatedEmailProvider(per_second=10, now=clock.now)
    notification = send_notification(COMMUNITY, [person])

    drain(
        make_runner(
            make_handler(provider=provider, log=delivery_log, slots=send_slots, clock=clock)
        ),
        clock,
        rounds=2,
    )

    [job] = jobs_of(session_factory, COMMUNITY)
    assert (job["status"], job["attempts"], job["last_error"]) == (
        "failed",
        1,
        f"PermanentJobError: {NO_ACTIVE_ACCOUNT}",
    )
    assert provider.accepted() == []
    [logged] = delivery_log.of_notification(COMMUNITY, notification)
    assert logged.result is DeliveryResult.REJECTED


def test_the_job_is_saved_with_the_fact_or_not_at_all(
    open_resident: Callable[..., UUID],
    session_factory: sessionmaker[Session],
    clock: ManualClock,
) -> None:
    person = open_resident(COMMUNITY)
    with session_factory() as session:
        set_community_context(session, COMMUNITY)
        notify(session, clock, community_id=COMMUNITY, recipients=[person], subject="s", body="b")
        session.rollback()
    assert jobs_of(session_factory, COMMUNITY) == []


def test_notify_rejects_an_invalid_message_before_queueing(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    with session_factory() as session:
        set_community_context(session, COMMUNITY)
        with pytest.raises(InvalidMessage):
            notify(
                session, clock, community_id=COMMUNITY, recipients=[uuid4()], subject="", body="b"
            )


def test_another_community_never_sees_the_jobs(
    open_resident: Callable[..., UUID],
    send_notification: Callable[..., UUID],
    session_factory: sessionmaker[Session],
) -> None:
    send_notification(COMMUNITY, [open_resident(COMMUNITY)])
    other = uuid4()
    assert jobs_of(session_factory, other) == []
    with session_factory() as session:
        set_community_context(session, other)
        assert session.execute(text("SELECT count(*) FROM shared.job")).scalar_one() == 0


def test_active_account_email_ignores_missing_and_disabled_accounts(
    open_account: Callable[..., AccountId],
    session_factory: sessionmaker[Session],
    clock: ManualClock,
) -> None:
    account = open_account("ana@example.com")
    with session_factory() as session:
        assert active_account_email(session, account) == "ana@example.com"
        assert active_account_email(session, uuid4()) is None
    disable(session_factory, account, clock)
    with session_factory() as session:
        assert active_account_email(session, account) is None
