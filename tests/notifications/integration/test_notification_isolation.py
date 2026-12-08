"""`notifications.notification` under row-level security, as the application role: the text of a
notification never crosses communities, cannot be rewritten, and is not copied into the jobs."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker
from tests.notifications.integration.conftest import drain, jobs_of, make_handler

from mi_conjunto.notifications.adapters.dynamodb_delivery_log import DynamoDbDeliveryLog
from mi_conjunto.notifications.adapters.postgres_notifications import PostgresNotifications
from mi_conjunto.notifications.adapters.postgres_send_slots import PostgresSendSlots
from mi_conjunto.notifications.adapters.simulated_email import SimulatedEmailProvider
from mi_conjunto.notifications.application.send_email import NO_ACTIVE_ACCOUNT, NO_NOTIFICATION
from mi_conjunto.notifications.domain.notification import DeliveryResult, Message
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock, enqueue_job
from mi_conjunto.shared.application.run_jobs import RunJobs

A = uuid4()
B = uuid4()


def count(session_factory: sessionmaker[Session], community_id: UUID | None) -> int:
    with session_factory() as session:
        if community_id is not None:
            set_community_context(session, community_id)
        found: int = session.execute(
            text("SELECT count(*) FROM notifications.notification")
        ).scalar_one()
    return found


def test_the_text_is_stored_once_and_never_copied_into_the_jobs(
    open_resident: Callable[..., UUID],
    send_notification: Callable[..., UUID],
    session_factory: sessionmaker[Session],
) -> None:
    persons = [open_resident(A, f"vecino{n}@example.com") for n in range(3)]
    notification = send_notification(A, persons, subject="Convocatoria")

    with session_factory() as session:
        set_community_context(session, A)
        stored = PostgresNotifications(session).message_of(A, notification)
        payloads = session.execute(text("SELECT payload FROM shared.job")).scalars().all()
    assert stored is not None and stored.subject == "Convocatoria"
    assert count(session_factory, A) == 1
    assert len(payloads) == 3
    assert all(set(payload) == {"notification_id", "person_id"} for payload in payloads)


def test_another_community_never_sees_the_text(
    open_resident: Callable[..., UUID],
    send_notification: Callable[..., UUID],
    session_factory: sessionmaker[Session],
) -> None:
    notification = send_notification(A, [open_resident(A)])
    assert count(session_factory, B) == 0
    assert count(session_factory, None) == 0  # no context, no rows
    with session_factory() as session:
        set_community_context(session, B)
        # Even asking with A's id from inside B: RLS hides it (FORCE applies to this role, so
        # the repository's own community filter cannot be observed separately here).
        assert PostgresNotifications(session).message_of(A, notification) is None
        assert PostgresNotifications(session).message_of(B, notification) is None


def test_a_text_for_another_community_is_rejected(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    with session_factory() as session:
        set_community_context(session, B)
        with pytest.raises(ProgrammingError, match="row-level security"):
            PostgresNotifications(session).save(A, uuid4(), Message("s", "b"), clock.now())
    assert count(session_factory, A) == 0


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE notifications.notification SET body = 'otro'",
        "DELETE FROM notifications.notification",
    ],
)
def test_the_application_role_can_neither_rewrite_nor_delete_a_text(
    open_resident: Callable[..., UUID],
    send_notification: Callable[..., UUID],
    session_factory: sessionmaker[Session],
    statement: str,
) -> None:
    send_notification(A, [open_resident(A)])
    with session_factory() as session:
        set_community_context(session, A)
        with pytest.raises(DBAPIError, match="permission denied"):
            session.execute(text(statement))
    assert count(session_factory, A) == 1


def test_a_job_naming_another_communitys_notification_fails_without_sending(
    open_resident: Callable[..., UUID],
    send_notification: Callable[..., UUID],
    make_runner: Callable[..., RunJobs],
    send_slots: PostgresSendSlots,
    delivery_log: DynamoDbDeliveryLog,
    session_factory: sessionmaker[Session],
    clock: ManualClock,
) -> None:
    person = open_resident(A)
    notification_of_a = send_notification(A, [person])
    with session_factory() as session:  # a forged job in B pointing at A's notification
        set_community_context(session, B)
        enqueue_job(
            session,
            community_id=B,
            kind="notifications.send_email",
            payload={"notification_id": str(notification_of_a), "person_id": str(person)},
            now=clock.now(),
        )
        session.commit()
    provider = SimulatedEmailProvider(per_second=1000, now=clock.now)

    drain(
        make_runner(
            make_handler(provider=provider, log=delivery_log, slots=send_slots, clock=clock)
        ),
        clock,
        rounds=2,
    )

    [forged] = jobs_of(session_factory, B)
    assert forged["status"] == "failed"
    assert forged["last_error"] == f"PermanentJobError: {NO_NOTIFICATION}"
    assert [email.to for email in provider.accepted()] == ["ana@example.com"]  # A's own job


def test_a_job_naming_a_person_of_another_community_sends_nothing(
    open_resident: Callable[..., UUID],
    send_notification: Callable[..., UUID],
    make_runner: Callable[..., RunJobs],
    send_slots: PostgresSendSlots,
    delivery_log: DynamoDbDeliveryLog,
    session_factory: sessionmaker[Session],
    clock: ManualClock,
) -> None:
    stranger = open_resident(B, "otra@example.com")  # a person of B, named by a job of A
    notification = send_notification(A, [stranger])
    provider = SimulatedEmailProvider(per_second=1000, now=clock.now)

    drain(
        make_runner(
            make_handler(provider=provider, log=delivery_log, slots=send_slots, clock=clock)
        ),
        clock,
        rounds=2,
    )

    [job] = jobs_of(session_factory, A)
    assert (job["status"], job["last_error"]) == (
        "failed",
        f"PermanentJobError: {NO_ACTIVE_ACCOUNT}",
    )
    assert provider.accepted() == []
    [logged] = delivery_log.of_notification(A, notification)
    assert logged.result is DeliveryResult.REJECTED
