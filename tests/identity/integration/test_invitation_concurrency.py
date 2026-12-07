"""(C) rules of M7 under truly simultaneous requests, against PostgreSQL as the application role.

- An invitation is used once: of N simultaneous activations exactly one opens the account.
- One open invitation per address: simultaneous invitations leave exactly one.

Each competitor has its own session and waits at a barrier, so they really overlap; a competitor
that raised anything but the expected rejection fails the test.
"""

from __future__ import annotations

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
)
from mi_conjunto.identity.application.activate import ActivateCommand, ActivateInvitation
from mi_conjunto.identity.application.invite import Invite, InviteCommand
from mi_conjunto.identity.domain.access_token import AccessToken
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.identity.domain.invitation import (
    InvalidInvitation,
    InvitationId,
    InvitationRefused,
)
from mi_conjunto.shared.api import ManualClock

COMPETITORS = 8


class StubAccessTokens:
    def issue(self, account_id: AccountId, now: datetime) -> AccessToken:
        return AccessToken(f"access-{uuid4()}", now + timedelta(minutes=15))


class NoEvents:
    def publish(self, event: object) -> None:
        pass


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
                PostgresInvitations(session),
                PostgresAccountRepository(session),
                hasher,
                clock,
                NoEvents(),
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


def test_simultaneous_invitations_from_two_communities_leave_one_open_and_refuse_the_rest(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    """The policy check runs under the address lock: with no lock, two communities would each
    see no open invitation and the unique index would fail one of them with a database error
    instead of the domain's refusal."""
    origins = [uuid4(), uuid4()]
    turn = iter(range(COMPETITORS))

    def invite_from_a_community() -> bool:
        origin = origins[next(turn) % 2]
        with session_factory() as session:
            try:
                Invite(
                    PostgresAccountRepository(session),
                    PostgresInvitations(session),
                    SharedInvitationEmailQueue(session),
                    clock,
                )(InviteCommand("bea@example.com", "Bea Ruiz", origin=origin))
            except InvitationRefused:
                return False
            session.commit()
            return True

    results = run_together(invite_from_a_community)

    assert results.count(True) == 1
    with session_factory() as session:
        open_count = session.execute(
            text(
                "SELECT count(*) FROM identity.invitation "
                "WHERE email = 'bea@example.com' AND used_at IS NULL AND superseded_at IS NULL"
            )
        ).scalar_one()
    assert open_count == 1
