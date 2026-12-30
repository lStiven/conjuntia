"""Convening an assembly against PostgreSQL (M11.1): the notice queued in the same transaction,
in unit order, once per owner; who convenes and who reads; isolation; nothing half written."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session, sessionmaker
from tests.assemblies.integration.refusals import refusal
from tests.residents.integration.support import (
    ADMIN,
    GRANTOR,
    make_administrator,
    member,
    new_community,
    new_unit,
    people,
    roles,
)

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.domain.person import PersonId
from mi_conjunto.residents.domain.roles import GUARD
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

Headers = Callable[..., dict[str, str]]
EMAILS = "SELECT payload->>'person_id' FROM shared.job WHERE kind = 'notifications.send_email'"


def convene(
    client: TestClient,
    headers: dict[str, str],
    community: UUID,
    clock: ManualClock,
    days: int = 20,
    key: str | None = None,
) -> Any:
    return client.post(
        f"/communities/{community}/assemblies",
        json={
            "title": "Asamblea ordinaria 2027",
            "location": "Salón comunal",
            "scheduled_at": (clock.now() + timedelta(days=days)).isoformat(),
        },
        headers={**headers, "Idempotency-Key": key or uuid4().hex},
    )


def _keyed(headers: dict[str, str]) -> dict[str, str]:
    return {**headers, "Idempotency-Key": uuid4().hex}


def community_with_admin(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
    auth_headers: Headers,
    nit: str = "900123456-8",
    email: str = "admin@example.com",
) -> tuple[CommunityId, dict[str, str]]:
    community = new_community(session_factory, nit)
    _, admin = member(session_factory, open_account, clock, community, email)
    make_administrator(session_factory, clock, community, admin)
    return community, auth_headers(email)


def own(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
    community: CommunityId,
    number: str,
    email: str,
    full_name: str = "Bea Ruiz",
) -> PersonId:
    unit = new_unit(session_factory, community, number)
    _, person = member(session_factory, open_account, clock, community, email, full_name)
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, unit, person, ADMIN)
    return person


def queued(session_factory: sessionmaker[Session], community: CommunityId) -> list[str]:
    with session_factory() as session:
        set_community_context(session, community)
        return list(
            session.scalars(text(EMAILS + " ORDER BY run_after, id")),
        )


def assemblies_of(session_factory: sessionmaker[Session], community: CommunityId) -> int:
    with session_factory() as session:
        set_community_context(session, community)
        return int(session.scalar(text("SELECT count(*) FROM assemblies.assembly")) or 0)


def test_convening_queues_one_notice_per_owner_in_unit_order(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ten = own(session_factory, open_account, clock, community, "10", "ten@example.com")
    two = own(session_factory, open_account, clock, community, "2", "two@example.com")

    made = convene(client, admin, community, clock)

    assert made.status_code == 201, made.text
    body = made.json()
    assert body["status"] == "convened"
    assert body["whatsapp_text"].startswith("Asamblea: Asamblea ordinaria 2027.")
    assert "Salón comunal" in body["whatsapp_text"]
    assert queued(session_factory, community) == [str(two), str(ten)]  # unit 2 before unit 10
    assert assemblies_of(session_factory, community) == 1


def test_an_owner_of_two_units_gets_the_notice_once(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    first = own(session_factory, open_account, clock, community, "1", "dos@example.com")
    second_unit = new_unit(session_factory, community, "2")
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, second_unit, first, ADMIN)

    assert convene(client, admin, community, clock).status_code == 201

    assert queued(session_factory, community) == [str(first)]


def test_too_little_notice_is_refused_and_writes_nothing(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    own(session_factory, open_account, clock, community, "1", "one@example.com")

    refused = convene(client, admin, community, clock, days=5)

    assert refused.status_code == 422, refused.text
    assert "15 days" in refused.json()["detail"]
    assert assemblies_of(session_factory, community) == 0
    assert queued(session_factory, community) == []


def test_a_community_without_owners_answers_409_and_writes_nothing(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)

    refused = convene(client, admin, community, clock)

    assert refusal(refused) == (409, "no_recipients")
    assert assemblies_of(session_factory, community) == 0


def test_only_events_convene_creates_and_an_owner_reads(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    own(session_factory, open_account, clock, community, "1", "owner@example.com")
    open_account("stranger@example.com")
    owner, stranger = auth_headers("owner@example.com"), auth_headers("stranger@example.com")

    assert convene(client, owner, community, clock).status_code == 403
    assert convene(client, stranger, community, clock).status_code == 404  # not a member
    made = convene(client, admin, community, clock).json()

    listed = client.get(f"/communities/{community}/assemblies", headers=owner)
    one = client.get(f"/communities/{community}/assemblies/{made['id']}", headers=owner)
    assert [a["id"] for a in listed.json()] == [made["id"]]
    assert one.status_code == 200 and one.json()["title"] == "Asamblea ordinaria 2027"
    assert client.get(f"/communities/{community}/assemblies", headers=stranger).status_code == 404


def test_another_communitys_assembly_answers_like_a_missing_one(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    mine, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    theirs, other_admin = community_with_admin(
        session_factory, open_account, clock, auth_headers, "900123457-5", "other@example.com"
    )
    own(session_factory, open_account, clock, theirs, "1", "theirs@example.com")
    foreign = convene(client, other_admin, theirs, clock).json()["id"]

    asked = client.get(f"/communities/{mine}/assemblies/{foreign}", headers=admin)
    missing = client.get(f"/communities/{mine}/assemblies/{UUID(int=1)}", headers=admin)

    assert asked.status_code == missing.status_code == 404
    assert asked.json() == missing.json()
    assert client.get(f"/communities/{mine}/assemblies", headers=admin).json() == []
    assert assemblies_of(session_factory, mine) == 0


def test_an_assembly_is_never_deleted_by_the_application_role(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    own(session_factory, open_account, clock, community, "1", "owner@example.com")
    assert convene(client, admin, community, clock).status_code == 201

    with session_factory() as session, pytest.raises(ProgrammingError):
        set_community_context(session, community)
        session.execute(text("DELETE FROM assemblies.assembly"))


def test_a_title_at_the_limit_still_produces_a_valid_notice(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    own(session_factory, open_account, clock, community, "1", "owner@example.com")
    url = f"/communities/{community}/assemblies"
    when = (clock.now() + timedelta(days=20)).isoformat()

    longest = client.post(
        url, json={"title": "T" * 150, "scheduled_at": when}, headers=_keyed(admin)
    )
    too_long = client.post(
        url, json={"title": "T" * 151, "scheduled_at": when}, headers=_keyed(admin)
    )

    assert longest.status_code == 201, longest.text  # the subject stays within 200 characters
    assert too_long.status_code == 422


def test_a_date_that_cannot_be_written_in_local_time_is_a_422_not_a_500(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    own(session_factory, open_account, clock, community, "1", "owner@example.com")

    far = client.post(
        f"/communities/{community}/assemblies",
        json={"title": "Lejana", "scheduled_at": "9999-12-31T23:00:00-12:00"},
        headers=_keyed(admin),
    )

    assert far.status_code == 422, far.text
    assert assemblies_of(session_factory, community) == 0


def test_staff_without_a_unit_cannot_read_assemblies(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    own(session_factory, open_account, clock, community, "1", "owner@example.com")
    _, guard = member(session_factory, open_account, clock, community, "guard@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = roles(session, clock)
        role = use.seed_system_roles(community)[GUARD]
        use.assign(community, GRANTOR, guard, role.id, None)
    made = convene(client, admin, community, clock).json()
    staff = auth_headers("guard@example.com")

    listed = client.get(f"/communities/{community}/assemblies", headers=staff)
    one = client.get(f"/communities/{community}/assemblies/{made['id']}", headers=staff)

    assert refusal(listed) == refusal(one) == (403, "may_not_read")


def test_a_repeated_request_with_the_same_key_returns_the_same_assembly_and_sends_nothing_again(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    owner = own(session_factory, open_account, clock, community, "1", "owner@example.com")

    first = convene(client, admin, community, clock, key="same-key-123")
    again = convene(client, admin, community, clock, key="same-key-123")

    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json() == first.json()
    assert assemblies_of(session_factory, community) == 1
    assert queued(session_factory, community) == [str(owner)]  # one notice, not two


def test_the_same_key_for_a_different_assembly_is_a_409_and_writes_nothing(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    own(session_factory, open_account, clock, community, "1", "owner@example.com")
    assert convene(client, admin, community, clock, key="same-key-123").status_code == 201

    other = convene(client, admin, community, clock, days=30, key="same-key-123")

    assert refusal(other) == (409, "idempotency_key_reused")
    assert assemblies_of(session_factory, community) == 1


def test_the_key_is_required_and_scoped_to_its_community(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    mine, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    theirs, other_admin = community_with_admin(
        session_factory, open_account, clock, auth_headers, "900123457-5", "other@example.com"
    )
    own(session_factory, open_account, clock, mine, "1", "mine@example.com")
    own(session_factory, open_account, clock, theirs, "1", "theirs@example.com")
    body = {"title": "Sin clave", "scheduled_at": (clock.now() + timedelta(days=20)).isoformat()}

    missing = client.post(f"/communities/{mine}/assemblies", json=body, headers=admin)
    short = client.post(
        f"/communities/{mine}/assemblies", json=body, headers={**admin, "Idempotency-Key": "abc"}
    )

    assert missing.status_code == short.status_code == 422
    # The same key in another community is another assembly, not a repeat.
    assert convene(client, admin, mine, clock, key="shared-key-1").status_code == 201
    assert convene(client, other_admin, theirs, clock, key="shared-key-1").status_code == 201
