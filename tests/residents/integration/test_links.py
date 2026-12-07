"""Linking persons to accounts, and the membership table, against PostgreSQL (M8.2b)."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.identity.adapters.postgres import PostgresAccountRepository
from mi_conjunto.identity.api import Email, InvitationActivated
from mi_conjunto.identity.domain.account import Account, AccountId
from mi_conjunto.residents.adapters.reactions import link_waiting_persons
from mi_conjunto.residents.application.ports import AccountAlreadyLinked
from mi_conjunto.residents.domain.person import DocumentType
from mi_conjunto.shared.adapters.community_context import set_community_context

from .support import ADMIN, NOW, new_community, people

ADDRESS = "ana@example.com"


def open_account(session_factory: sessionmaker[Session], email: str = ADDRESS) -> AccountId:
    account = Account.open(
        id=AccountId(uuid4()),
        email=Email.parse(email),
        full_name="Ana Gómez",
        password_hash="$argon2id$v=19$m=8,t=1,p=1$c2FsdA$aGFzaA",
        now=NOW,
    )
    with session_factory.begin() as session:
        assert PostgresAccountRepository(session).add(account)
    return account.id


def register_at(
    session_factory: sessionmaker[Session], community: CommunityId, email: str, document: str
) -> UUID:
    with session_factory.begin() as session:
        set_community_context(session, community)
        return (
            people(session)
            .register_person(
                community,
                ADMIN,
                full_name="Ana Gómez",
                document_type=DocumentType.CC,
                document_number=document,
                is_minor=False,
                email=email,
                link_account=True,
            )
            .id
        )


def stored(session_factory: sessionmaker[Session], community: CommunityId, person: UUID) -> tuple:
    with session_factory() as session:
        set_community_context(session, community)
        row = session.execute(
            text("SELECT account_id, invited_email FROM residents.person WHERE id = :id"),
            {"id": person},
        ).one()
        members = session.execute(
            text("SELECT account_id, person_id FROM residents.membership")
        ).all()
    return tuple(row), [tuple(m) for m in members]


def test_registering_at_an_address_that_has_an_account_links_the_person_at_once(
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)
    account = open_account(session_factory)

    person = register_at(session_factory, community, ADDRESS, "1234567")

    row, members = stored(session_factory, community, person)
    assert row == (account, None)
    assert members == [(account, person)]


def test_registering_at_an_unknown_address_waits_for_the_invitation(
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)

    person = register_at(session_factory, community, ADDRESS, "1234567")

    row, members = stored(session_factory, community, person)
    assert row == (None, ADDRESS)
    assert members == []


def test_a_second_person_for_an_account_of_the_same_community_is_refused(
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)
    open_account(session_factory)
    register_at(session_factory, community, ADDRESS, "1234567")

    with pytest.raises(AccountAlreadyLinked):
        register_at(session_factory, community, ADDRESS, "7654321")


def test_an_activation_links_the_persons_waiting_in_every_community(
    session_factory: sessionmaker[Session],
) -> None:
    first, second = new_community(session_factory), new_community(session_factory, "800197268-4")
    waiting_a = register_at(session_factory, first, ADDRESS, "1234567")
    waiting_b = register_at(session_factory, second, ADDRESS, "1234567")
    elsewhere = register_at(session_factory, second, "bea@example.com", "7654321")
    account = open_account(session_factory)

    with session_factory.begin() as session:
        link_waiting_persons(session, InvitationActivated(account, Email.parse(ADDRESS)))
        # The same session, right after the reaction: no community is left set for the next one.
        assert session.execute(text("SELECT count(*) FROM residents.person")).scalar_one() == 0

    assert stored(session_factory, first, waiting_a) == ((account, None), [(account, waiting_a)])
    assert stored(session_factory, second, waiting_b)[0] == (account, None)
    assert stored(session_factory, second, elsewhere)[0] == (None, "bea@example.com")
    with session_factory() as session:  # no community context is left behind
        assert session.execute(text("SELECT count(*) FROM residents.person")).scalar_one() == 0


def membership_ids(session_factory: sessionmaker[Session], account: UUID | None) -> list[UUID]:
    """What `residents.membership` shows with only `app.account_id` set: no community."""
    with session_factory() as session:
        if account is not None:
            session.execute(
                text("SELECT set_config('app.account_id', :id, true)"), {"id": str(account)}
            )
        return list(session.execute(text("SELECT person_id FROM residents.membership")).scalars())


def test_an_account_reads_its_memberships_in_every_community_and_nobody_elses(
    session_factory: sessionmaker[Session],
) -> None:
    first, second = new_community(session_factory), new_community(session_factory, "800197268-4")
    account, other = open_account(session_factory), open_account(session_factory, "bea@example.com")
    mine_a = register_at(session_factory, first, ADDRESS, "1234567")
    mine_b = register_at(session_factory, second, ADDRESS, "1234567")
    theirs = register_at(session_factory, first, "bea@example.com", "7654321")

    assert sorted(membership_ids(session_factory, account)) == sorted([mine_a, mine_b])
    assert membership_ids(session_factory, other) == [theirs]
    assert membership_ids(session_factory, uuid4()) == []
    assert membership_ids(session_factory, None) == []  # fails closed with no account


def test_the_account_context_never_opens_the_other_tables_nor_writes_memberships(
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)
    account = open_account(session_factory)
    person = register_at(session_factory, community, ADDRESS, "1234567")
    with session_factory() as session:
        session.execute(
            text("SELECT set_config('app.account_id', :id, true)"), {"id": str(account)}
        )
        assert session.execute(text("SELECT count(*) FROM residents.person")).scalar_one() == 0
        with pytest.raises(DBAPIError):  # a write needs the community context
            session.execute(
                text("INSERT INTO residents.membership VALUES (:a, :c, :p)"),
                {"a": account, "c": community, "p": person},
            )


@pytest.mark.parametrize(
    "statement",
    ["UPDATE residents.membership SET person_id = person_id", "DELETE FROM residents.membership"],
)
def test_a_membership_is_never_edited_or_deleted(
    session_factory: sessionmaker[Session], statement: str
) -> None:
    community = new_community(session_factory)
    open_account(session_factory)
    register_at(session_factory, community, ADDRESS, "1234567")
    with session_factory() as session:
        set_community_context(session, community)
        with pytest.raises(ProgrammingError, match="permission denied"):
            session.execute(text(statement))
