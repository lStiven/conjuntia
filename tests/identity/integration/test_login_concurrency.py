"""(C) The per-email login limit holds under simultaneous attempts: at most five wrong passwords
per email are evaluated in a window, however many arrive at the same instant.

Each competitor comes from its own IP, so only the per-email limit is in play (the per-IP limit
is an unlocked count, see the module `CLAUDE.md`). Competitors run the use case on their own
session as the application role, released together by a barrier. Every count then waits on a
second barrier, with a timeout, so that without the per-address lock all of them have read
"no failures yet" before any records one: the test fails every time. With the lock the barrier
times out, because the others wait their turn, and the competitors go through one by one.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import datetime
from threading import Barrier, BrokenBarrierError

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker
from tests.conftest import CHEAP_ARGON2, TEST_JWT_SECRET

from mi_conjunto.identity.adapters.argon2_hasher import Argon2PasswordHasher
from mi_conjunto.identity.adapters.jwt_tokens import JwtAccessTokens
from mi_conjunto.identity.adapters.postgres import (
    PostgresAccountRepository,
    PostgresLoginAttempts,
    lock_address,
)
from mi_conjunto.identity.adapters.refresh_tokens import PostgresRefreshTokens, RandomSecretTokens
from mi_conjunto.identity.adapters.tables import LoginAttemptRow
from mi_conjunto.identity.application.login import Login, LoginRejected, LoginRejection
from mi_conjunto.identity.application.sessions import Session as OpenSession
from mi_conjunto.identity.application.sessions import StartSession
from mi_conjunto.identity.domain.account import AccountId, Email
from mi_conjunto.identity.domain.login_policy import MAX_FAILURES_PER_EMAIL, RecentFailures
from mi_conjunto.shared.api import ManualClock

COMPETITORS = 12  # below the connection pool, so waiting for the lock never starves it
TIMEOUT = 20  # seconds: a stuck thread fails the test instead of hanging the suite
HOLD = 1  # seconds a count waits for the others when nothing makes them take turns
EMAIL = "ana@example.com"


class HeldOpenAttempts(PostgresLoginAttempts):
    """Counts, then waits for the other competitors to have counted too."""

    def __init__(self, session: Session, counted: Barrier) -> None:
        super().__init__(session)
        self._counted = counted

    def recent_failures(self, email: Email, ip: str, since: datetime) -> RecentFailures:
        failures = super().recent_failures(email, ip, since)
        with suppress(BrokenBarrierError):
            self._counted.wait(timeout=HOLD)
        return failures


def login_for(
    session: Session, clock: ManualClock, attempts: PostgresLoginAttempts | None = None
) -> Login:
    return Login(
        PostgresAccountRepository(session),
        Argon2PasswordHasher(CHEAP_ARGON2),
        StartSession(
            PostgresRefreshTokens(session),
            RandomSecretTokens(),
            JwtAccessTokens(TEST_JWT_SECRET),
            clock,
        ),
        attempts or PostgresLoginAttempts(session),
        clock,
    )


def attempt(
    session_factory: sessionmaker[Session],
    clock: ManualClock,
    password: str,
    ip: str,
    start_line: Barrier,
    counted: Barrier,
) -> OpenSession | LoginRejected:
    with session_factory() as session:
        login = login_for(session, clock, HeldOpenAttempts(session, counted))
        start_line.wait(timeout=TIMEOUT)
        outcome = login(EMAIL, password, ip)
        session.commit()  # as the route does, before answering
    return outcome


def test_simultaneous_wrong_passwords_never_exceed_the_email_limit(
    session_factory: sessionmaker[Session],
    clock: ManualClock,
    open_account: Callable[..., AccountId],
) -> None:
    open_account()
    start_line = Barrier(COMPETITORS)
    counted = Barrier(COMPETITORS)

    with ThreadPoolExecutor(max_workers=COMPETITORS) as pool:
        futures = [
            pool.submit(
                attempt, session_factory, clock, f"wrong-{n}", f"10.0.0.{n}", start_line, counted
            )
            for n in range(COMPETITORS)
        ]
        outcomes = [future.result(timeout=TIMEOUT) for future in futures]

    wrong = [o for o in outcomes if o == LoginRejected(LoginRejection.INVALID_CREDENTIALS)]
    blocked = [o for o in outcomes if isinstance(o, LoginRejected) and o.retry_after is not None]
    assert len(wrong) == MAX_FAILURES_PER_EMAIL
    assert len(blocked) == COMPETITORS - MAX_FAILURES_PER_EMAIL
    with session_factory() as session:
        recorded = session.scalar(select(func.count()).select_from(LoginAttemptRow))
    assert recorded == MAX_FAILURES_PER_EMAIL


def test_an_address_already_blocked_answers_429_without_waiting_for_its_lock(
    session_factory: sessionmaker[Session],
    clock: ManualClock,
    open_account: Callable[..., AccountId],
) -> None:
    """A flood at a blocked address must not queue on the lock: each waiter would hold a pooled
    connection. Someone else holds the address's lock; the blocked login still answers."""
    open_account()
    with session_factory.begin() as session:
        attempts = PostgresLoginAttempts(session)
        for n in range(MAX_FAILURES_PER_EMAIL):
            attempts.record_failure(Email.parse(EMAIL), f"10.0.1.{n}", clock.now())

    pool = ThreadPoolExecutor(max_workers=1)
    with session_factory() as holder:
        lock_address(holder, EMAIL)  # held until the rollback below
        try:
            outcome = pool.submit(lambda: _blocked_login(session_factory, clock)).result(
                timeout=TIMEOUT
            )
        finally:
            # Release the lock before joining the thread: if the fast path regressed, the thread
            # waits on it, and joining first would hang the run instead of failing the test.
            holder.rollback()
            pool.shutdown(wait=True)

    assert outcome.reason is LoginRejection.TOO_MANY_ATTEMPTS
    assert outcome.retry_after is not None


def _blocked_login(session_factory: sessionmaker[Session], clock: ManualClock) -> LoginRejected:
    with session_factory() as session:
        outcome = login_for(session, clock)(EMAIL, "whatever password", "10.0.2.1")
        session.commit()
    assert isinstance(outcome, LoginRejected)
    return outcome
