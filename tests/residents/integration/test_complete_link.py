"""M8.3: a community administrator finishes the link of a person waiting for an account."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker
from tests.conftest import INVITATION_TOKENS, PASSWORD, ManualClock

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.identity.api import INVITATION_EMAIL
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.identity.domain.invitation import COOLDOWN, InvitationId
from mi_conjunto.residents.domain.person import DocumentType
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.adapters.tables import JobRow

from .support import ADMIN, BEA, make_administrator, member, new_community, new_unit, people

CAI = "cai@example.com"


def waiting(
    session_factory: sessionmaker[Session],
    community: CommunityId,
    email: str,
    document: str = "44556677",
) -> UUID:
    with session_factory.begin() as session:
        set_community_context(session, community)
        person = people(session).register_person(
            community,
            ADMIN,
            full_name="Cai Soto",
            document_type=DocumentType.CC,
            document_number=document,
            is_minor=False,
            email=email,
            link_account=False,
        )
    assert person.account_id is None
    return person.id


def test_a_waiting_person_is_invited_then_linked_once_the_account_exists(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    _, bea = member(session_factory, open_account, clock, community)
    make_administrator(session_factory, clock, community, bea)
    boss = auth_headers(BEA)
    person = waiting(session_factory, community, CAI)
    url = f"/communities/{community}/people/{person}/invitation"

    first = client.post(url, headers=boss)
    assert (first.status_code, first.json()) == (200, {"outcome": "invited"})
    with session_factory() as session:
        set_community_context(session, community)
        jobs = session.scalars(select(JobRow).where(JobRow.kind == INVITATION_EMAIL)).all()
    assert [job.community_id for job in jobs] == [community]  # the community's own job

    # Asking again at once is refused (cooldown); after it, the open invitation is replaced.
    assert client.post(url, headers=boss).status_code == 409
    clock.advance(COOLDOWN + timedelta(seconds=1))
    assert client.post(url, headers=boss).json() == {"outcome": "invited"}

    open_account(CAI)  # the account appears some other way
    done = client.post(url, headers=boss)
    assert (done.status_code, done.json()) == (200, {"outcome": "linked"})
    assert client.post(url, headers=boss).status_code == 409  # nothing left to complete


def test_a_person_staff_invited_is_linked_when_the_address_activates(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    """Completing the link vouches for the address (a resident's registration alone does not,
    see `test_people_routes`): the activation that follows links the person."""
    community = new_community(session_factory)
    _, bea = member(session_factory, open_account, clock, community)
    make_administrator(session_factory, clock, community, bea)
    person = waiting(session_factory, community, CAI)
    url = f"/communities/{community}/people/{person}/invitation"
    assert client.post(url, headers=auth_headers(BEA)).json() == {"outcome": "invited"}
    with session_factory() as session:
        invitation = session.execute(
            text("SELECT id FROM identity.invitation WHERE email = :email"), {"email": CAI}
        ).scalar_one()

    activated = client.post(
        "/identity/invitations/activate",
        json={"token": INVITATION_TOKENS.issue(InvitationId(invitation)), "password": PASSWORD},
    )

    assert activated.status_code == 201
    with session_factory() as session:
        set_community_context(session, community)
        account = session.execute(
            text("SELECT account_id FROM residents.person WHERE id = :id"), {"id": person}
        ).scalar_one()
    assert account == UUID(activated.json()["id"])


def test_only_units_manage_completes_a_link_and_unknown_people_are_404(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    other = new_community(session_factory, "800197268-4")
    _, bea = member(session_factory, open_account, clock, community)
    make_administrator(session_factory, clock, community, bea)
    person = waiting(session_factory, community, CAI)
    member(session_factory, open_account, clock, community, "dan@example.com")
    base = f"/communities/{community}/people"

    assert client.post(f"{base}/{person}/invitation").status_code == 401
    # Dan is linked but holds no role or relation yet: no standing, so 404 like a stranger.
    assert (
        client.post(
            f"{base}/{person}/invitation", headers=auth_headers("dan@example.com")
        ).status_code
        == 404
    )
    boss = auth_headers(BEA)
    assert client.post(f"{base}/{UUID(int=7)}/invitation", headers=boss).status_code == 404
    # The administrator of one community cannot reach another's people.
    assert (
        client.post(f"/communities/{other}/people/{person}/invitation", headers=boss).status_code
        == 404
    )


def test_a_member_with_only_configure_gets_403_and_a_disabled_account_is_refused(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    _, bea = member(session_factory, open_account, clock, community)
    _, dan = member(session_factory, open_account, clock, community, "dan@example.com")
    make_administrator(session_factory, clock, community, bea)
    boss = auth_headers(BEA)
    role = client.post(
        f"/communities/{community}/roles",
        json={"name": "Config", "permissions": ["community.configure"]},
        headers=boss,
    )
    assert (
        client.post(
            f"/communities/{community}/role-assignments",
            json={"person_id": str(dan), "role_id": role.json()["id"]},
            headers=boss,
        ).status_code
        == 201
    )
    person = waiting(session_factory, community, CAI)
    url = f"/communities/{community}/people/{person}/invitation"
    assert client.post(url, headers=auth_headers("dan@example.com")).status_code == 403

    disabled = open_account(CAI)
    with session_factory.begin() as session:
        session.execute(
            text("UPDATE identity.account SET disabled_at = now() WHERE id = :id"),
            {"id": disabled},
        )
    refused = client.post(url, headers=boss)
    assert (refused.status_code, CAI in refused.text) == (409, False)


def test_a_community_never_retires_another_inviters_open_invitation(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    first, second = new_community(session_factory), new_community(session_factory, "800197268-4")
    _, bea = member(session_factory, open_account, clock, first)
    make_administrator(session_factory, clock, first, bea)
    _, cai = member(session_factory, open_account, clock, second, "dan@example.com")
    make_administrator(session_factory, clock, second, cai)
    open_account("root@example.com", administrator=True)
    mine = waiting(session_factory, first, CAI)
    theirs = waiting(session_factory, second, CAI, document="55667788")
    url_first = f"/communities/{first}/people/{mine}/invitation"
    url_second = f"/communities/{second}/people/{theirs}/invitation"

    assert client.post(url_first, headers=auth_headers(BEA)).status_code == 200
    clock.advance(COOLDOWN + timedelta(seconds=1))
    refused = client.post(url_second, headers=auth_headers("dan@example.com"))
    assert refused.status_code == 409

    # The platform may replace any open invitation.
    platform = client.post(
        "/identity/invitations",
        json={"email": CAI, "full_name": "Cai Soto"},
        headers=auth_headers("root@example.com"),
    )
    assert platform.status_code == 201


def test_a_refused_invitation_keeps_the_staffs_vouch_so_the_activation_links_both_communities(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    """Community B's staff ask for the invitation and are refused (A's is open). Their vouch for
    the address must survive that 409: when Cai activates A's invitation, B's person is linked
    too, as it was before vouching existed."""
    first, second = new_community(session_factory), new_community(session_factory, "800197268-4")
    _, bea = member(session_factory, open_account, clock, first)
    make_administrator(session_factory, clock, first, bea)
    _, dan = member(session_factory, open_account, clock, second, "dan@example.com")
    make_administrator(session_factory, clock, second, dan)
    mine = waiting(session_factory, first, CAI)
    theirs = waiting(session_factory, second, CAI, document="55667788")
    assert (
        client.post(
            f"/communities/{first}/people/{mine}/invitation", headers=auth_headers(BEA)
        ).status_code
        == 200
    )
    clock.advance(COOLDOWN + timedelta(seconds=1))
    refused = client.post(
        f"/communities/{second}/people/{theirs}/invitation",
        headers=auth_headers("dan@example.com"),
    )
    assert refused.status_code == 409
    with session_factory() as session:
        invitation = session.execute(
            text("SELECT id FROM identity.invitation WHERE email = :email AND used_at IS NULL"),
            {"email": CAI},
        ).scalar_one()

    activated = client.post(
        "/identity/invitations/activate",
        json={"token": INVITATION_TOKENS.issue(InvitationId(invitation)), "password": PASSWORD},
    )

    assert activated.status_code == 201
    for community, person in ((first, mine), (second, theirs)):
        with session_factory() as session:
            set_community_context(session, community)
            account = session.execute(
                text("SELECT account_id FROM residents.person WHERE id = :id"), {"id": person}
            ).scalar_one()
        assert account == UUID(activated.json()["id"])


def test_staff_registering_an_address_without_account_sends_the_invitation(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    _, bea = member(session_factory, open_account, clock, community)
    make_administrator(session_factory, clock, community, bea)
    person = {
        "person": {
            "full_name": "Cai Soto",
            "document_type": "CC",
            "document_number": "44556677",
            "email": CAI,
        }
    }
    done = client.post(
        f"/communities/{community}/units/{unit}/owners", json=person, headers=auth_headers(BEA)
    )
    assert done.status_code == 201
    with session_factory() as session:
        set_community_context(session, community)
        jobs = session.scalars(select(JobRow).where(JobRow.kind == INVITATION_EMAIL)).all()
    assert [job.community_id for job in jobs] == [community]


def test_a_refused_invitation_leaves_the_registration_standing_and_residents_never_invite(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    first, second = new_community(session_factory), new_community(session_factory, "800197268-4")
    unit = new_unit(session_factory, second)
    _, bea = member(session_factory, open_account, clock, first)
    make_administrator(session_factory, clock, first, bea)
    _, dan = member(session_factory, open_account, clock, second, "dan@example.com")
    make_administrator(session_factory, clock, second, dan)
    held = waiting(session_factory, first, CAI)
    opened = client.post(
        f"/communities/{first}/people/{held}/invitation", headers=auth_headers(BEA)
    )
    assert opened.status_code == 200  # the first community's invitation for CAI is open

    person = {
        "person": {
            "full_name": "Cai Soto",
            "document_type": "CC",
            "document_number": "77889900",
            "email": CAI,
        }
    }
    done = client.post(
        f"/communities/{second}/units/{unit}/owners",
        json=person,
        headers=auth_headers("dan@example.com"),
    )
    assert done.status_code == 201  # refused invitation, registration stands, person waits
    with session_factory() as session:
        set_community_context(session, second)
        assert session.scalars(select(JobRow).where(JobRow.kind == INVITATION_EMAIL)).all() == []
