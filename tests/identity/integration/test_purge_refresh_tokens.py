"""The daily clean-up of ended sessions, run through the real queue as a global job."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.identity.adapters import jobs as identity_jobs
from mi_conjunto.identity.adapters.refresh_tokens import PostgresRefreshTokens, RandomSecretTokens
from mi_conjunto.identity.api import PURGE_REFRESH_TOKENS, PurgeRefreshTokensHandler
from mi_conjunto.shared.adapters.job_queue import (
    PostgresJobExecutor,
    PostgresJobQueue,
    enqueue_job,
)
from mi_conjunto.shared.api import ManualClock
from mi_conjunto.shared.application.run_jobs import RunJobs


def account(session: Session) -> UUID:
    account_id = uuid4()
    session.execute(
        text(
            "INSERT INTO identity.account (id, email, full_name, password_hash, created_at) "
            "VALUES (:id, :email, 'Ana', 'x', now())"
        ),
        {"id": account_id, "email": f"{account_id}@example.com"},
    )
    return account_id


def family(session: Session, owner: UUID, *, family_ends: datetime, tokens: int = 3) -> UUID:
    """A session of `tokens` tokens (the first one is the family's) whose limit is `family_ends`."""
    first = uuid4()
    for index in range(tokens):
        token_id = first if index == 0 else uuid4()
        session.execute(
            text(
                "INSERT INTO identity.refresh_token (id, family_id, account_id, token_hash, "
                "issued_at, expires_at, family_expires_at) "
                "VALUES (:id, :family, :account, :hash, :issued, :expires, :ends)"
            ),
            {
                "id": token_id,
                "family": first,
                "account": owner,
                "hash": token_id.bytes + token_id.bytes,
                "issued": family_ends - timedelta(days=30),
                "expires": family_ends - timedelta(days=1),
                "ends": family_ends,
            },
        )
    return first


def runner(worker_engine: Engine, factory: sessionmaker[Session], clock: ManualClock) -> RunJobs:
    return RunJobs(
        PostgresJobQueue(worker_engine),
        PostgresJobExecutor(factory, {PURGE_REFRESH_TOKENS: PurgeRefreshTokensHandler(clock)}),
        clock,
        elapsed=lambda: 0.0,
        jitter=lambda: 0.0,
    )


def queue_first(session: Session, clock: ManualClock) -> None:
    enqueue_job(session, community_id=None, kind=PURGE_REFRESH_TOKENS, payload={}, now=clock.now())


def test_families_ended_more_than_30_days_ago_go_whole_and_the_next_run_is_a_day_later(
    session_factory: sessionmaker[Session], worker_engine: Engine, clock: ManualClock
) -> None:
    now = clock.now()
    with session_factory.begin() as session:
        owner = account(session)
        old = family(session, owner, family_ends=now - timedelta(days=30, seconds=1))
        edge = family(session, owner, family_ends=now - timedelta(days=30))
        recent = family(session, owner, family_ends=now - timedelta(days=5))
        live = family(session, owner, family_ends=now + timedelta(days=10))
        queue_first(session, clock)

    report = runner(worker_engine, session_factory, clock)(budget_seconds=1)

    assert (report.processed, report.failed) == (1, 0)
    with session_factory() as session:
        left = set(session.scalars(text("SELECT DISTINCT family_id FROM identity.refresh_token")))
        count = session.scalars(text("SELECT count(*) FROM identity.refresh_token")).one()
        pending = session.scalars(
            text("SELECT run_after FROM shared.job WHERE status = 'pending'")
        ).all()
        accounts = session.scalars(text("SELECT count(*) FROM identity.account")).one()
    assert old not in left  # the whole family: its first token and the others
    assert left == {edge, recent, live}  # exactly 30 days after the limit is kept
    assert count == 9  # nothing of the kept families was touched
    assert accounts == 1
    assert pending == [now + timedelta(days=1)]


def test_the_chain_continues_every_day(
    session_factory: sessionmaker[Session], worker_engine: Engine, clock: ManualClock
) -> None:
    with session_factory.begin() as session:
        queue_first(session, clock)
    run = runner(worker_engine, session_factory, clock)

    for _ in range(3):
        assert run(budget_seconds=1).processed == 1
        assert run(budget_seconds=1).processed == 0  # the successor waits for its day
        clock.advance(timedelta(days=1))

    with session_factory() as session:
        states = session.execute(
            text("SELECT status, count(*) FROM shared.job GROUP BY status ORDER BY status")
        ).all()
    assert [(status, jobs) for status, jobs in states] == [("done", 3), ("pending", 1)]


def test_a_failed_run_rolls_back_its_successor_and_the_retry_queues_exactly_one(
    session_factory: sessionmaker[Session],
    worker_engine: Engine,
    clock: ManualClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Failing:
        def __init__(self, session: Session) -> None:
            self._session = session

        def delete_families_expired_before(self, instant: object) -> int:
            raise RuntimeError("the delete failed after the successor was queued")

    with session_factory.begin() as session:
        family(session, account(session), family_ends=clock.now() - timedelta(days=60), tokens=2)
        queue_first(session, clock)
    run = runner(worker_engine, session_factory, clock)

    with monkeypatch.context() as broken:
        broken.setattr(identity_jobs, "PostgresRefreshTokens", Failing)
        assert run(budget_seconds=1).failed == 1

    def snapshot() -> tuple[int, list[tuple[str, int]]]:
        with session_factory() as session:
            tokens = session.scalars(text("SELECT count(*) FROM identity.refresh_token")).one()
            states = session.execute(
                text("SELECT status, count(*) FROM shared.job GROUP BY status ORDER BY status")
            ).all()
        return tokens, [(status, jobs) for status, jobs in states]

    assert snapshot() == (2, [("pending", 1)])  # nothing of the failed run survived

    clock.advance(timedelta(hours=1))  # past any backoff
    assert run(budget_seconds=1).processed == 1
    assert snapshot() == (0, [("done", 1), ("pending", 1)])  # exactly one successor


def test_a_refresh_waiting_for_a_family_the_clean_up_deletes_finds_no_token(
    session_factory: sessionmaker[Session], owner_engine: Engine, clock: ManualClock
) -> None:
    """The lookup saw the token, then the purge committed its delete while `lock` waited for
    the family's first token: the token is unknown (a 401), not a crash (a 500)."""
    secret = RandomSecretTokens().new()
    digest = RandomSecretTokens().digest(secret)
    with session_factory.begin() as session:
        first = family(
            session, account(session), family_ends=clock.now() - timedelta(days=60), tokens=1
        )
        session.execute(
            text("UPDATE identity.refresh_token SET token_hash = :hash WHERE id = :id"),
            {"hash": digest, "id": first},
        )

    def lock() -> object:
        with session_factory() as other:
            return PostgresRefreshTokens(other).lock(digest)

    with session_factory() as purge, ThreadPoolExecutor(max_workers=1) as pool:
        PostgresRefreshTokens(purge).delete_families_expired_before(clock.now())  # not committed
        waiting = pool.submit(lock)
        blocked = 0
        # AUTOCOMMIT: inside one transaction PostgreSQL freezes `pg_stat_activity` at its first
        # read, so the loop would keep seeing the instant before `lock` started waiting.
        with owner_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as watcher:
            for _ in range(200):  # until `lock` is blocked on the purge's row lock
                blocked = watcher.execute(
                    text(
                        "SELECT count(*) FROM pg_stat_activity "
                        "WHERE wait_event_type = 'Lock' AND datname = current_database()"
                    )
                ).scalar_one()
                if blocked:
                    break
                time.sleep(0.05)
        purge.commit()  # always, so a failed assertion below cannot leave `lock` waiting forever
        assert blocked == 1
        assert waiting.result(timeout=10) is None
