"""(C) A person registered at an address while its invitation is being activated is never left
waiting: both paths take the address's lock, so one sees the other (residents `CLAUDE.md`)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event, Timer
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.conftest import CHEAP_ARGON2, PASSWORD

from mi_conjunto.identity.adapters.argon2_hasher import Argon2PasswordHasher
from mi_conjunto.identity.adapters.jobs import SharedInvitationEmailQueue
from mi_conjunto.identity.adapters.postgres import PostgresAccountRepository, PostgresInvitations
from mi_conjunto.identity.api import InvitationActivated
from mi_conjunto.identity.application.activate import ActivateCommand, ActivateInvitation
from mi_conjunto.identity.application.invite import Invite, InviteCommand
from mi_conjunto.residents.adapters.postgres_repositories import (
    PostgresMembershipRepository,
    PostgresPersonRepository,
)
from mi_conjunto.residents.adapters.reactions import link_waiting_persons
from mi_conjunto.residents.application.links import Links
from mi_conjunto.residents.application.ports import AccountAlreadyLinked
from mi_conjunto.residents.domain.person import DocumentType
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .support import ADMIN, NOW, new_community, people, register

ADDRESS = "ana@example.com"
GIVE_THE_OTHER_A_CHANCE = 1.0  # seconds the activation waits for a registration to finish


def test_registering_during_an_activation_leaves_the_person_linked(
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)
    clock = ManualClock(NOW)
    with session_factory.begin() as session:
        invitation = Invite(
            PostgresAccountRepository(session),
            PostgresInvitations(session),
            SharedInvitationEmailQueue(session),
            clock,
        )(InviteCommand(ADDRESS, "Ana Gómez"))
    account_opened, registered, activation_reacted = Event(), Event(), Event()

    class Reaction:
        """Runs where the activation publishes: the account exists, nothing is committed.
        Without the address lock the registration finishes now, unseen by the reaction."""

        def __init__(self, session: Session) -> None:
            self._session = session

        def publish(self, event: object) -> None:
            assert isinstance(event, InvitationActivated)
            account_opened.set()
            registered.wait(GIVE_THE_OTHER_A_CHANCE)
            link_waiting_persons(self._session, event)
            activation_reacted.set()

    def activate() -> None:
        with session_factory() as session:
            ActivateInvitation(
                PostgresInvitations(session),
                PostgresAccountRepository(session),
                Argon2PasswordHasher(CHEAP_ARGON2),
                clock,
                Reaction(session),
            )(ActivateCommand(invitation.id, PASSWORD))
            session.commit()

    def register() -> None:
        account_opened.wait()
        with session_factory() as session:
            set_community_context(session, community)
            people(session).register_person(
                community,
                ADMIN,
                full_name="Ana Gómez",
                document_type=DocumentType.CC,
                document_number="1234567",
                is_minor=False,
                email=ADDRESS,
                link_account=True,
            )
            registered.set()
            activation_reacted.wait(GIVE_THE_OTHER_A_CHANCE * 5)  # commit after the reaction
            session.commit()

    with ThreadPoolExecutor(max_workers=2) as pool:
        for future in [pool.submit(activate), pool.submit(register)]:
            future.result()

    with session_factory() as session:
        set_community_context(session, community)
        waiting = session.execute(
            text("SELECT count(*) FROM residents.person WHERE account_id IS NULL")
        ).scalar_one()
        members = session.execute(text("SELECT count(*) FROM residents.membership")).scalar_one()
    assert (waiting, members) == (0, 1)


def test_two_links_of_one_account_at_once_leave_one_and_refuse_the_other(
    session_factory: sessionmaker[Session],
) -> None:
    """The check inside the `UPDATE` cannot see an uncommitted link: the unique constraint
    decides, and its violation is the same refusal (409), not a server error."""
    community = new_community(session_factory)
    first = register(session_factory, community)
    second = register(session_factory, community)
    account = uuid4()
    holding, may_commit = Event(), Event()

    def link_and_hold() -> None:
        with session_factory() as session:
            set_community_context(session, community)
            Links(PostgresPersonRepository(session), PostgresMembershipRepository(session)).link(
                first, account
            )
            holding.set()
            may_commit.wait(5)
            session.commit()

    def link_second() -> str:
        holding.wait(5)
        with session_factory() as session:
            set_community_context(session, community)
            timer = Timer(0.5, may_commit.set)  # the first commits while this one waits
            timer.start()
            try:
                Links(
                    PostgresPersonRepository(session), PostgresMembershipRepository(session)
                ).link(second, account)
            except AccountAlreadyLinked:
                session.rollback()
                return "refused"
            session.commit()
            return "linked"

    with ThreadPoolExecutor(max_workers=2) as pool:
        holder = pool.submit(link_and_hold)
        outcome = pool.submit(link_second).result()
        holder.result()

    assert outcome == "refused"
    with session_factory() as session:
        set_community_context(session, community)
        assert (
            session.execute(
                text("SELECT count(*) FROM residents.person WHERE account_id IS NOT NULL")
            ).scalar_one()
            == 1
        )
