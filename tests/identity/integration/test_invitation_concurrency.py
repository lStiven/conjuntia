"""(C) rules of M7 under truly simultaneous requests, against PostgreSQL as the application role.

- An invitation is used once: of N simultaneous activations exactly one opens the account.
- One open invitation per address: simultaneous invitations leave exactly one.
- A refresh token is replaced once: of N simultaneous refreshes exactly one gets a new token.

Each competitor has its own session and waits at a barrier, so they really overlap; a competitor
that raised anything but the expected rejection fails the test.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.conftest import CHEAP_ARGON2, PASSWORD

from mi_conjunto.identity.adapters.argon2_hasher import Argon2PasswordHasher
from mi_conjunto.identity.adapters.jobs import SharedInvitationEmailQueue
from mi_conjunto.identity.adapters.postgres import (
    PostgresAccountRepository,
    PostgresInvitations,
    PostgresRefreshTokens,
)
from mi_conjunto.identity.adapters.refresh_codec import RandomRefreshTokenCodec
from mi_conjunto.identity.application.activate import ActivateCommand, ActivateInvitation
from mi_conjunto.identity.application.invite import Invite, InviteCommand
from mi_conjunto.identity.application.sessions import (
    EndSession,
    RefreshSession,
    Renewed,
    StartSession,
)
from mi_conjunto.identity.domain.access_token import AccessToken
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.identity.domain.invitation import InvalidInvitation, InvitationId
from mi_conjunto.shared.api import ManualClock

COMPETITORS = 8


class StubAccessTokens:
    def issue(self, account_id: AccountId, now: datetime) -> AccessToken:
        return AccessToken(f"access-{uuid4()}", now + timedelta(minutes=15))


def run_together[T](work: Callable[[], T]) -> list[T]:
    """Run `work` in COMPETITORS threads released at the same instant."""
    start = Barrier(COMPETITORS)

    def competitor() -> T:
        start.wait()
        return work()

    with ThreadPoolExecutor(max_workers=COMPETITORS) as pool:
        futures = [pool.submit(competitor) for _ in range(COMPETITORS)]
        return [future.result() for future in futures]  # re-raises anything unexpected


def invite_once(
    session_factory: sessionmaker[Session], clock: ManualClock, email: str
) -> InvitationId:
    with session_factory() as session:
        invitation = Invite(
            PostgresAccountRepository(session),
            PostgresInvitations(session),
            SharedInvitationEmailQueue(session),
            clock,
        )(InviteCommand(email, "Bea Ruiz"))
        session.commit()
    return invitation.id


def test_eight_simultaneous_activations_of_one_invitation_open_exactly_one_account(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    invitation_id = invite_once(session_factory, clock, "bea@example.com")
    hasher = Argon2PasswordHasher(CHEAP_ARGON2)

    def activate() -> str:
        with session_factory() as session:
            use_case = ActivateInvitation(
                PostgresInvitations(session), PostgresAccountRepository(session), hasher, clock
            )
            try:
                use_case(ActivateCommand(invitation_id, PASSWORD))
            except InvalidInvitation:  # the expected rejection, nothing else
                session.rollback()
                return "rejected"
            session.commit()
            return "opened"

    outcomes = run_together(activate)

    assert sorted(outcomes) == ["opened"] + ["rejected"] * (COMPETITORS - 1)
    with session_factory() as session:
        emails = session.execute(text("SELECT email FROM identity.account")).scalars().all()
        used = session.execute(
            text("SELECT count(*) FROM identity.invitation WHERE used_at IS NOT NULL")
        ).scalar_one()
    assert emails == ["bea@example.com"]
    assert used == 1


def test_eight_simultaneous_invitations_to_one_address_leave_exactly_one_open(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    ids = run_together(lambda: invite_once(session_factory, clock, "bea@example.com"))

    assert len(set(ids)) == COMPETITORS  # every request was answered with its own invitation
    with session_factory() as session:
        open_ids = (
            session.execute(
                text(
                    "SELECT id FROM identity.invitation "
                    "WHERE used_at IS NULL AND superseded_at IS NULL"
                )
            )
            .scalars()
            .all()
        )
        total = session.execute(text("SELECT count(*) FROM identity.invitation")).scalar_one()
        retired = session.execute(
            text("SELECT count(*) FROM identity.invitation WHERE superseded_at IS NOT NULL")
        ).scalar_one()
    assert len(open_ids) == 1
    assert open_ids[0] in {UUID(str(i)) for i in ids}
    assert (total, retired) == (COMPETITORS, COMPETITORS - 1)  # retired, never deleted


def test_eight_simultaneous_refreshes_of_one_token_replace_it_exactly_once(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    account_id = open_account()
    codec = RandomRefreshTokenCodec()
    with session_factory() as session:
        token = StartSession(PostgresRefreshTokens(session), codec, clock)(account_id).value
        session.commit()

    def refresh() -> str:
        with session_factory() as session:
            outcome = RefreshSession(
                PostgresAccountRepository(session),
                StubAccessTokens(),
                PostgresRefreshTokens(session),
                codec,
                clock,
            )(token)
            session.commit()
        return "renewed" if isinstance(outcome, Renewed) else "rejected"

    outcomes = run_together(refresh)

    assert sorted(outcomes) == ["rejected"] * (COMPETITORS - 1) + ["renewed"]
    with session_factory() as session:
        rows = session.execute(
            text(
                "SELECT used_at IS NOT NULL AS used, revoked_at IS NOT NULL AS revoked "
                "FROM identity.refresh_token"
            )
        ).all()
    # The original (replaced) and exactly one successor. Nobody was revoked: the losers came
    # within the grace, so they are two tabs and not a thief.
    assert len(rows) == 2
    assert sum(row.used for row in rows) == 1
    assert not any(row.revoked for row in rows)


def test_a_revocation_that_waits_for_a_renewal_also_revokes_the_token_it_issued(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    """The renewal is held open after issuing its new token; the revocation (a logout, or a
    replayed copy) starts meanwhile and must wait for it, then revoke that new token too.
    Without the per-session lock the revocation only sees the rows that existed when it began,
    and the new token survives. Ordered by hand, not by luck: the revocation is known to be
    blocked before the renewal commits."""
    account_id = open_account()
    codec = RandomRefreshTokenCodec()
    with session_factory() as session:
        token = StartSession(PostgresRefreshTokens(session), codec, clock)(account_id).value
        session.commit()

    def blocked_sessions() -> int:
        with session_factory() as probe:
            return probe.execute(
                text(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE datname = current_database() AND wait_event_type = 'Lock'"
                )
            ).scalar_one()

    def log_out() -> None:
        with session_factory() as session:
            EndSession(PostgresRefreshTokens(session), codec, clock)(token)
            session.commit()

    with session_factory() as renewing:
        outcome = RefreshSession(
            PostgresAccountRepository(renewing),
            StubAccessTokens(),
            PostgresRefreshTokens(renewing),
            codec,
            clock,
        )(token)  # the new token exists, uncommitted
        assert isinstance(outcome, Renewed)
        with ThreadPoolExecutor(max_workers=1) as pool:
            revocation = pool.submit(log_out)
            deadline = time.monotonic() + 10
            while blocked_sessions() == 0:
                assert time.monotonic() < deadline, "the revocation never started waiting"
                time.sleep(0.01)
            renewing.commit()
            revocation.result()

    with session_factory() as session:
        alive = session.execute(
            text("SELECT count(*) FROM identity.refresh_token WHERE revoked_at IS NULL")
        ).scalar_one()
    assert alive == 0


def test_a_renewal_that_waits_for_a_revocation_is_refused(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    """The other order: the revocation is held open, the renewal must not slip a new token in."""
    account_id = open_account()
    codec = RandomRefreshTokenCodec()
    with session_factory() as session:
        token = StartSession(PostgresRefreshTokens(session), codec, clock)(account_id).value
        session.commit()

    def renew() -> str:
        with session_factory() as session:
            outcome = RefreshSession(
                PostgresAccountRepository(session),
                StubAccessTokens(),
                PostgresRefreshTokens(session),
                codec,
                clock,
            )(token)
            session.commit()
        return "renewed" if isinstance(outcome, Renewed) else "rejected"

    with session_factory() as ending:
        EndSession(PostgresRefreshTokens(ending), codec, clock)(token)  # uncommitted
        with ThreadPoolExecutor(max_workers=1) as pool:
            renewal = pool.submit(renew)
            ending.commit()
            outcome = renewal.result()

    assert outcome == "rejected"
    with session_factory() as session:
        alive = session.execute(
            text("SELECT count(*) FROM identity.refresh_token WHERE revoked_at IS NULL")
        ).scalar_one()
    assert alive == 0
