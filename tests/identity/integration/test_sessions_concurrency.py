"""(C) A stolen refresh token always ends the whole session, even when the owner refreshes at
the same instant; and two refreshes of one token at once never deadlock or share a token.

Competitors run the use cases as the application role, each on its own session, released
together by a barrier. Checked against the mechanism: locking only the presented token instead
of its whole family lets the owner's new token escape the revocation, and the first test fails.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from tests.conftest import TEST_JWT_SECRET

from mi_conjunto.identity.adapters.jwt_tokens import JwtAccessTokens
from mi_conjunto.identity.adapters.postgres import PostgresAccountRepository
from mi_conjunto.identity.adapters.refresh_tokens import PostgresRefreshTokens, RandomSecretTokens
from mi_conjunto.identity.adapters.tables import RefreshTokenRow
from mi_conjunto.identity.application.sessions import (
    EndSession,
    RefreshSession,
    SessionRejected,
    StartSession,
)
from mi_conjunto.identity.application.sessions import (
    Session as OpenSession,
)
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.identity.domain.session import REUSE_GRACE
from mi_conjunto.shared.api import ManualClock

ROUNDS = 15
TOKENS = JwtAccessTokens(TEST_JWT_SECRET)


def start(session_factory: sessionmaker[Session], clock: ManualClock, account: AccountId) -> str:
    with session_factory.begin() as session:
        opened = StartSession(PostgresRefreshTokens(session), RandomSecretTokens(), TOKENS, clock)(
            account
        )
    return opened.refresh


def refresh_once(
    session_factory: sessionmaker[Session], clock: ManualClock, token: str, start_line: Barrier
) -> OpenSession | SessionRejected:
    with session_factory() as session:
        use_case = RefreshSession(
            PostgresRefreshTokens(session),
            RandomSecretTokens(),
            TOKENS,
            PostgresAccountRepository(session),
            clock,
        )
        start_line.wait()
        outcome = use_case(token)
        session.commit()
    return outcome


def live_tokens(session_factory: sessionmaker[Session]) -> int:
    with session_factory() as session:
        return len(
            session.scalars(
                select(RefreshTokenRow.id).where(RefreshTokenRow.revoked_at.is_(None))
            ).all()
        )


def test_a_stolen_token_ends_the_session_even_while_the_owner_refreshes(
    session_factory: sessionmaker[Session],
    clock: ManualClock,
    open_account: Callable[..., AccountId],
) -> None:
    account = open_account()
    for _ in range(ROUNDS):
        stolen = start(session_factory, clock, account)
        owners = refresh_once(session_factory, clock, stolen, Barrier(1))
        assert isinstance(owners, OpenSession)
        clock.advance(REUSE_GRACE + timedelta(seconds=1))
        start_line = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as pool:
            thief = pool.submit(refresh_once, session_factory, clock, stolen, start_line)
            owner = pool.submit(refresh_once, session_factory, clock, owners.refresh, start_line)
            outcomes = thief.result(), owner.result()

        assert outcomes[0] == SessionRejected()  # the thief never gets in
        assert live_tokens(session_factory) == 0  # and nothing of that session survives


def test_two_refreshes_of_one_token_at_once_get_two_distinct_tokens(
    session_factory: sessionmaker[Session],
    clock: ManualClock,
    open_account: Callable[..., AccountId],
) -> None:
    account = open_account()
    token = start(session_factory, clock, account)
    start_line = Barrier(2)

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(
            pool.map(lambda _: refresh_once(session_factory, clock, token, start_line), range(2))
        )

    assert all(isinstance(outcome, OpenSession) for outcome in outcomes)  # two tabs, both in
    new_tokens = {outcome.refresh for outcome in outcomes if isinstance(outcome, OpenSession)}
    assert len(new_tokens) == 2
    with session_factory() as session:
        rows = session.scalars(select(RefreshTokenRow)).all()
    assert len(rows) == 3
    assert len({row.token_hash for row in rows}) == 3
    assert len({row.family_id for row in rows}) == 1


def test_a_thief_the_owner_and_a_logout_at_once_never_deadlock(
    session_factory: sessionmaker[Session],
    clock: ManualClock,
    open_account: Callable[..., AccountId],
) -> None:
    """Three changes of one session at the same instant: a deadlock or any other database
    error would surface from the threads and fail the test."""
    account = open_account()
    for _ in range(ROUNDS):
        stolen = start(session_factory, clock, account)
        owners = refresh_once(session_factory, clock, stolen, Barrier(1))
        assert isinstance(owners, OpenSession)
        clock.advance(REUSE_GRACE + timedelta(seconds=1))
        start_line = Barrier(3)

        def log_out(token: str, start_line: Barrier = start_line) -> None:
            with session_factory() as session:
                end = EndSession(PostgresRefreshTokens(session), RandomSecretTokens(), clock)
                start_line.wait()
                end(token)
                session.commit()

        with ThreadPoolExecutor(max_workers=3) as pool:
            thief = pool.submit(refresh_once, session_factory, clock, stolen, start_line)
            owner = pool.submit(refresh_once, session_factory, clock, owners.refresh, start_line)
            logout = pool.submit(log_out, owners.refresh)
            assert thief.result() == SessionRejected()
            owner.result()
            logout.result()

        assert live_tokens(session_factory) == 0
