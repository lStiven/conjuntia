"""(C) Interrupted notice: everyone gets 1 notification, nobody gets 2.
(C) A job that fails 5 times stays failed with its error and is not retried again.

Two workers (two overlapping cron calls) run at once, each on its own connections, as the
worker and application roles. Checked against the mechanism: if the provider ignored the
idempotency key (the job id), the attempts that died after sending would send again and the
first test fails; if the queue handed one job to both workers, a send would repeat too.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

from sqlalchemy.orm import Session, sessionmaker
from tests.notifications.integration.conftest import drain, jobs_of, make_handler

from mi_conjunto.identity.api import AccountId
from mi_conjunto.notifications.adapters.dynamodb_delivery_log import DynamoDbDeliveryLog
from mi_conjunto.notifications.adapters.postgres_send_slots import PostgresSendSlots
from mi_conjunto.notifications.adapters.simulated_email import SimulatedEmailProvider
from mi_conjunto.notifications.domain.notification import (
    Delivery,
    DeliveryResult,
    ProviderUnavailable,
)
from mi_conjunto.shared.api import ManualClock
from mi_conjunto.shared.application.run_jobs import RunJobs

COMMUNITY = uuid4()
PEOPLE = 30
WORKERS = 2


class FlakyProvider:
    """Goes down after `up_for` sends, until `recover()`: the notice stops halfway."""

    def __init__(self, inner: SimulatedEmailProvider, up_for: int) -> None:
        self.inner = inner
        self.name = inner.name
        self._left = up_for
        self._lock = threading.Lock()
        self.calls = 0

    def recover(self) -> None:
        with self._lock:
            self._left = 10**9

    def send(self, *, idempotency_key: UUID, to: str, subject: str, body: str) -> None:
        with self._lock:
            self.calls += 1
            if self._left <= 0:
                raise ProviderUnavailable()
            self._left -= 1
        self.inner.send(idempotency_key=idempotency_key, to=to, subject=subject, body=body)


class DyingAfterSend:
    """The process dies after the provider accepted, before the commit: once per job, for
    every third job. The job's transaction rolls back and the job runs again."""

    def __init__(self, inner: DynamoDbDeliveryLog) -> None:
        self.inner = inner
        self._died: set[UUID] = set()
        self._seen = 0
        self._lock = threading.Lock()

    def record(self, delivery: Delivery) -> None:
        with self._lock:
            self._seen += 1
            die = self._seen % 3 == 0 and delivery.job_id not in self._died
            if die:
                self._died.add(delivery.job_id)
        if die:
            raise RuntimeError("process died before committing")
        self.inner.record(delivery)


def run_at_once(runner: RunJobs) -> None:
    start = Barrier(WORKERS)

    def work(_: int) -> None:
        start.wait()
        runner(budget_seconds=1)

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        list(pool.map(work, range(WORKERS)))


def test_an_interrupted_notice_reaches_everyone_exactly_once(
    open_account: Callable[..., AccountId],
    send_notification: Callable[..., UUID],
    make_runner: Callable[..., RunJobs],
    send_slots: PostgresSendSlots,
    delivery_log: DynamoDbDeliveryLog,
    session_factory: sessionmaker[Session],
    clock: ManualClock,
) -> None:
    addresses = [f"vecino{n}@example.com" for n in range(PEOPLE)]
    accounts = [open_account(address) for address in addresses]
    notification = send_notification(COMMUNITY, accounts)
    email = SimulatedEmailProvider(per_second=1000, now=clock.now)
    provider = FlakyProvider(email, up_for=PEOPLE // 2)
    dying = DyingAfterSend(delivery_log)
    runner = make_runner(make_handler(provider=provider, log=dying, slots=send_slots, clock=clock))

    run_at_once(runner)  # stops halfway: the provider goes down
    assert 0 < len(email.accepted()) < PEOPLE
    provider.recover()
    for _ in range(4):  # the retries come due and resume the notice
        drain(runner, clock, rounds=1)
        run_at_once(runner)

    assert [email.delivered_to(address) for address in addresses] == [1] * PEOPLE
    assert len(email.accepted()) == PEOPLE
    assert dying._died  # some attempts really died after sending
    assert {job["status"] for job in jobs_of(session_factory, COMMUNITY)} == {"done"}
    log = delivery_log.of_notification(COMMUNITY, notification)
    assert sorted(d.account_id for d in log) == sorted(accounts)
    assert {d.result for d in log} == {DeliveryResult.SENT}


def test_a_job_that_fails_5_times_stays_failed_and_is_not_retried(
    open_account: Callable[..., AccountId],
    send_notification: Callable[..., UUID],
    make_runner: Callable[..., RunJobs],
    send_slots: PostgresSendSlots,
    delivery_log: DynamoDbDeliveryLog,
    session_factory: sessionmaker[Session],
    clock: ManualClock,
) -> None:
    accounts = [open_account(f"vecino{n}@example.com") for n in range(3)]
    send_notification(COMMUNITY, accounts)
    down = FlakyProvider(SimulatedEmailProvider(per_second=1000, now=clock.now), up_for=0)
    runner = make_runner(
        make_handler(provider=down, log=delivery_log, slots=send_slots, clock=clock)
    )

    for _ in range(8):  # more rounds than attempts: nothing runs after the fifth
        run_at_once(runner)
        drain(runner, clock, rounds=1)

    jobs = jobs_of(session_factory, COMMUNITY)
    assert [(job["status"], job["attempts"]) for job in jobs] == [("failed", 5)] * 3
    assert {job["last_error"] for job in jobs} == {"ProviderUnavailable"}
    assert down.calls == 5 * 3
    assert delivery_log.received_by(COMMUNITY, accounts[0]) == []
