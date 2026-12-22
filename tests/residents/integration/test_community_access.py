"""`CommunityAccess`: who gets in, in what order, and what the handler receives (M8.2c)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Annotated, Any, cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.adapters import access
from mi_conjunto.residents.adapters.access import CommunityAccess
from mi_conjunto.residents.domain.actor import Actor
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.person import DocumentType, PersonId
from mi_conjunto.residents.domain.roles import AssignmentId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import DbSession, ManualClock, local_date

from .support import (
    ADMIN,
    BEA,
    GRANTOR,
    make_administrator,
    member,
    new_community,
    new_unit,
    people,
    roles,
)


@pytest.fixture(autouse=True)
def probe(client: TestClient) -> None:
    app = cast(FastAPI, client.app)  # the app `create_app` built; the probe is the route under test

    def staff_only(
        actor: Annotated[Actor, CommunityAccess(Permission.UNITS_MANAGE)], session: DbSession
    ) -> dict[str, Any]:
        seen = session.execute(
            text("SELECT current_setting('app.community_id', true)")
        ).scalar_one()
        return {
            "is_platform": actor.is_platform,
            "read_only": actor.read_only,
            "person": None if actor.person_id is None else str(actor.person_id),
            "community_in_context": seen,
            "permissions": sorted(actor.permissions),
        }

    def any_member(actor: Annotated[Actor, CommunityAccess()]) -> dict[str, Any]:
        return {"relations": [(str(r.unit_id), r.kind.value, r.leased) for r in actor.relations]}

    app.add_api_route("/communities/{community_id}/probe/staff", staff_only, methods=["GET"])
    app.add_api_route("/communities/{community_id}/probe/staff", staff_only, methods=["POST"])
    app.add_api_route("/communities/{community_id}/probe/member", any_member, methods=["GET"])


def get(client: TestClient, headers: dict[str, str], community: UUID, path: str = "staff") -> Any:
    return client.get(f"/communities/{community}/probe/{path}", headers=headers)


def test_an_administrator_gets_in_with_their_permissions_and_the_community_context(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    _, person = member(session_factory, open_account, clock, community)
    make_administrator(session_factory, clock, community, person)

    response = get(client, auth_headers(BEA), community)

    assert response.status_code == 200
    body = response.json()
    assert body["person"] == str(person)
    assert body["community_in_context"] == str(community)
    assert body["permissions"] == sorted(p.value for p in Permission)
    assert body["is_platform"] is False


def test_a_member_without_the_permission_is_403_and_any_member_route_lets_them_in(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    _, person = member(session_factory, open_account, clock, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, unit, person, ADMIN)

    denied = get(client, auth_headers(BEA), community)
    allowed = get(client, auth_headers(BEA), community, "member")

    assert denied.status_code == 403
    assert allowed.status_code == 200
    assert allowed.json() == {"relations": [[str(unit), "owner", False]]}


def test_an_account_that_is_not_a_member_gets_the_answer_of_a_community_that_does_not_exist(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    mine, other = new_community(session_factory), new_community(session_factory, "800197268-4")
    _, person = member(session_factory, open_account, clock, mine)
    make_administrator(session_factory, clock, mine, person)

    elsewhere = get(client, auth_headers(BEA), other)
    missing = get(client, auth_headers(BEA), uuid4())

    assert elsewhere.status_code == missing.status_code == 404
    assert elsewhere.json() == missing.json() == {"detail": "Community not found"}


def test_a_revoked_or_expired_standing_stops_working_at_once(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    _, person = member(session_factory, open_account, clock, community)
    # A tenant whose lease is in force is a member; the day after it ends, they are not.
    with session_factory.begin() as session:
        set_community_context(session, community)
        owner = people(session, clock).register_person(
            community,
            ADMIN,
            full_name="Dueño",
            document_type=DocumentType.CC,
            document_number="55555555",
            is_minor=False,
            email="owner@example.com",
            link_account=True,
        )
        people(session, clock).register_owner(community, unit, PersonId(owner.id), ADMIN)
        people(session, clock).register_tenant(
            community,
            unit,
            person,
            owner_id=PersonId(owner.id),
            start=local_date(clock.now()),
            end=local_date(clock.now() + timedelta(days=2)),
            by=ADMIN,
        )

    assert get(client, auth_headers(BEA), community, "member").status_code == 200

    clock.advance(timedelta(days=3))

    assert get(client, auth_headers(BEA), community, "member").status_code == 404


def test_a_platform_administrator_gets_every_permission_in_any_community(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    community = new_community(session_factory)
    open_account("root@example.com", administrator=True)

    response = get(client, auth_headers("root@example.com"), community)

    assert response.status_code == 200
    assert response.json()["is_platform"] is True
    assert response.json()["community_in_context"] == str(community)


ROOT = "root@example.com"


def post(client: TestClient, headers: dict[str, str], community: UUID) -> Any:
    return client.post(f"/communities/{community}/probe/staff", headers=headers)


def test_a_platform_administrator_writes_while_the_community_has_no_administrator(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    """Onboarding loads the units before the first administrator exists (author, 2026-12-15)."""
    community = new_community(session_factory)
    open_account(ROOT, administrator=True)

    response = post(client, auth_headers(ROOT), community)

    assert response.status_code == 200
    assert response.json()["is_platform"] is True
    assert response.json()["read_only"] is False


def test_once_the_community_has_an_administrator_the_platform_only_reads(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    _, person = member(session_factory, open_account, clock, community)
    make_administrator(session_factory, clock, community, person)
    open_account(ROOT, administrator=True)
    headers = auth_headers(ROOT)

    read = get(client, headers, community)
    write = post(client, headers, community)

    assert read.status_code == 200
    assert read.json()["is_platform"] is True
    assert read.json()["read_only"] is True
    assert read.json()["permissions"] == sorted(p.value for p in Permission)
    # It knows the community exists, so the refusal is 403, never the 404 of a stranger.
    assert write.status_code == 403
    assert write.json() == {"detail": "Not allowed in this community"}


def test_an_ended_administrator_gives_the_platform_its_writes_back(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    """Only an administrator in force counts: one that ended (or will start) does not."""
    community = new_community(session_factory)
    _, bea = member(session_factory, open_account, clock, community)
    _, cai = member(session_factory, open_account, clock, community, "cai@example.com")
    ending = make_administrator(session_factory, clock, community, bea)
    staying = make_administrator(session_factory, clock, community, cai)
    open_account(ROOT, administrator=True)
    headers = auth_headers(ROOT)
    assert post(client, headers, community).status_code == 403

    with session_factory.begin() as session:
        set_community_context(session, community)
        roles(session, clock).end(community, GRANTOR, AssignmentId(ending))
    assert post(client, headers, community).status_code == 403  # Cai is still administrator

    with session_factory.begin() as session:
        # The last administrator cannot be ended through the use case; close it in the table,
        # as only a database operator could, to see the platform's writes come back.
        set_community_context(session, community)
        session.execute(
            text("UPDATE residents.role_assignment SET valid_until = :now WHERE id = :id"),
            {"now": clock.now(), "id": staying},
        )

    assert post(client, headers, community).status_code == 200


def test_a_platform_administrator_changes_a_community_through_a_role_of_their_own_person(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    _, bea = member(session_factory, open_account, clock, community)
    make_administrator(session_factory, clock, community, bea)

    def platform_account(email: str) -> AccountId:
        return open_account(email, administrator=True)

    _, root = member(session_factory, platform_account, clock, community, ROOT, "Raíz")
    headers = auth_headers(ROOT)
    # A person here with no role and no relation: still refused, and still 403.
    assert post(client, headers, community).status_code == 403

    make_administrator(session_factory, clock, community, root)
    write = post(client, headers, community)
    read = get(client, headers, community)

    assert write.status_code == 200
    assert write.json()["is_platform"] is False  # it acts as its person, audited as such
    assert write.json()["person"] == str(root)
    assert read.json()["is_platform"] is True  # a read still sees the platform's view
    assert read.json()["read_only"] is True


def test_the_standing_tells_the_web_that_the_platform_only_reads(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    open_account(ROOT, administrator=True)
    headers = auth_headers(ROOT)
    before = client.get(f"/communities/{community}/me", headers=headers)
    _, bea = member(session_factory, open_account, clock, community)
    make_administrator(session_factory, clock, community, bea)
    after = client.get(f"/communities/{community}/me", headers=headers)
    own = client.get(f"/communities/{community}/me", headers=auth_headers(BEA))

    assert before.json()["read_only"] is False
    assert after.json()["read_only"] is True
    assert own.json()["read_only"] is False


def test_no_token_is_401_before_anything_is_set_and_a_stranger_never_gets_the_community_context(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The pipeline's order: authenticate, account context, membership, and only then the
    community context."""
    steps: list[str] = []
    real_account, real_community = access.set_account_context, access.in_community

    def account_context(session: Session, account_id: UUID) -> None:
        steps.append("account")
        real_account(session, account_id)

    def community_context(session: Session, community_id: UUID) -> Any:
        steps.append("community")
        return real_community(session, community_id)

    monkeypatch.setattr(access, "set_account_context", account_context)
    monkeypatch.setattr(access, "in_community", community_context)
    community = new_community(session_factory)
    open_account("stranger@example.com")

    assert get(client, {}, community).status_code == 401
    assert steps == []

    assert get(client, auth_headers("stranger@example.com"), community).status_code == 404
    assert steps == ["account"]  # no membership: the community context is never set


def test_a_platform_administrator_gets_the_404_of_a_community_that_does_not_exist(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account("root@example.com", administrator=True)

    response = get(client, auth_headers("root@example.com"), uuid4())

    assert response.status_code == 404
    assert response.json() == {"detail": "Community not found"}


def test_a_members_community_context_is_set_only_after_their_membership_is_read(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    steps: list[str] = []
    real_account, real_community = access.set_account_context, access.in_community
    real_person_of = access.PostgresMembershipRepository.person_of

    def account_context(session: Session, account_id: UUID) -> None:
        steps.append("account")
        real_account(session, account_id)

    def person_of(self: Any, account_id: UUID, community_id: CommunityId) -> Any:
        steps.append("membership")
        return real_person_of(self, account_id, community_id)

    def community_context(session: Session, community_id: UUID) -> Any:
        steps.append("community")
        return real_community(session, community_id)

    monkeypatch.setattr(access, "set_account_context", account_context)
    monkeypatch.setattr(access.PostgresMembershipRepository, "person_of", person_of)
    monkeypatch.setattr(access, "in_community", community_context)
    community = new_community(session_factory)
    _, person = member(session_factory, open_account, clock, community)
    make_administrator(session_factory, clock, community, person)

    assert get(client, auth_headers(BEA), community).status_code == 200
    assert steps == ["account", "membership", "community"]


def test_ending_an_administrators_assignment_takes_effect_on_their_next_request(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    _, bea = member(session_factory, open_account, clock, community)
    _, cai = member(session_factory, open_account, clock, community, "cai@example.com")
    ending = make_administrator(session_factory, clock, community, bea)
    make_administrator(session_factory, clock, community, cai)  # one administrator must stay
    headers = auth_headers(BEA)
    assert get(client, headers, community).status_code == 200  # the same token throughout

    with session_factory.begin() as session:
        set_community_context(session, community)
        roles(session, clock).end(community, GRANTOR, AssignmentId(ending))

    assert get(client, headers, community).status_code == 404  # no role and no relation left
