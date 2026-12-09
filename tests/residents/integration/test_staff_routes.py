"""`POST /communities/{community_id}/staff` (author, 2026-12-09): a person who works for the
community without a unit (a guard), registered by `units.manage`, linked or invited, and given
access only through a role."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.adapters import postgres_repositories
from mi_conjunto.residents.adapters.postgres_repositories import PostgresChangeLog
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .support import ADMIN, BEA, make_administrator, member, new_community, new_unit, people

GUARD = "guardia@example.com"
STAFF = {
    "full_name": "Gil Portero",
    "document_type": "CC",
    "document_number": "80.123.456",
    "email": GUARD,
}

Headers = Callable[..., dict[str, str]]


def register(client: TestClient, headers: dict[str, str], community: UUID, **over: Any) -> Any:
    return client.post(f"/communities/{community}/staff", json={**STAFF, **over}, headers=headers)


def _administered(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
    auth_headers: Headers,
    nit: str = "900123456-8",
    email: str = BEA,
) -> tuple[CommunityId, dict[str, str]]:
    community = new_community(session_factory, nit)
    _, admin = member(session_factory, open_account, clock, community, email)
    make_administrator(session_factory, clock, community, admin)
    return community, auth_headers(email)


def _person(session_factory: sessionmaker[Session], community: UUID, person: str) -> Any:
    with session_factory() as session:
        set_community_context(session, community)
        return session.execute(
            text(
                "SELECT account_id, invited_email, link_on_activation FROM residents.person "
                "WHERE id = :p"
            ),
            {"p": person},
        ).one()


def test_staff_with_an_account_is_linked_and_becomes_a_guard_only_through_the_role(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = _administered(session_factory, open_account, clock, auth_headers)
    unit = new_unit(session_factory, community, "101")
    guard_account = open_account(GUARD)

    created = register(client, admin, community)

    assert created.status_code == 201, created.text
    person = created.json()["person_id"]
    assert _person(session_factory, community, person).account_id == guard_account
    guard = auth_headers(GUARD)
    # Registered but with no role and no unit: not a member yet.
    assert client.get(f"/communities/{community}/roles", headers=guard).status_code == 404
    roles = client.get(f"/communities/{community}/roles", headers=admin).json()
    guard_role = next(role["id"] for role in roles if role["name"] == "guard")
    assigned = client.post(
        f"/communities/{community}/role-assignments",
        json={"person_id": person, "role_id": guard_role},
        headers=admin,
    )
    assert assigned.status_code == 201, assigned.text
    # Now a member with `gatehouse.operate` only: no other staff permission, no unit.
    assert client.get(f"/communities/{community}/roles", headers=guard).status_code == 403
    relations = client.get(f"/communities/{community}/units/{unit}/relations", headers=guard)
    assert relations.status_code == 403
    # ...and what the role gives does work.
    assert client.get(f"/communities/{community}/gates", headers=guard).status_code == 200


def test_staff_without_an_account_waits_and_is_invited(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = _administered(session_factory, open_account, clock, auth_headers)

    created = register(client, admin, community)

    assert created.status_code == 201, created.text
    waiting = _person(session_factory, community, created.json()["person_id"])
    assert (waiting.account_id, waiting.invited_email) == (None, GUARD)
    assert waiting.link_on_activation is True  # staff vouched: the activation links them
    with session_factory() as session:
        set_community_context(session, community)
        invited = session.execute(
            text("SELECT count(*) FROM identity.invitation WHERE email = :e"), {"e": GUARD}
        ).scalar_one()
    assert invited == 1


def test_only_units_manage_registers_staff_and_the_usual_errors_answer(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = _administered(session_factory, open_account, clock, auth_headers)
    other, other_admin = _administered(
        session_factory, open_account, clock, auth_headers, "900654321-0", "otra@example.com"
    )
    unit = new_unit(session_factory, community, "101")
    _, owner = member(session_factory, open_account, clock, community, "duena@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, unit, owner, ADMIN)

    assert register(client, {}, community).status_code == 401
    assert register(client, auth_headers("duena@example.com"), community).status_code == 403
    foreign = register(client, other_admin, community)
    missing = register(client, other_admin, uuid4())
    assert (foreign.status_code, foreign.json()) == (missing.status_code, missing.json())
    assert foreign.status_code == 404
    assert register(client, admin, community, email="no-address").status_code == 422
    assert register(client, admin, community, document_number="x").status_code == 422
    assert register(client, admin, community, document_type="XX").status_code == 422
    assert register(client, admin, community).status_code == 201
    assert register(client, admin, community, email="otro@example.com").status_code == 409
    # The same document is free in another community.
    assert register(client, other_admin, other).status_code == 201


def test_an_address_whose_account_already_has_a_person_here_is_refused_and_leaves_nothing(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = _administered(session_factory, open_account, clock, auth_headers)
    member(session_factory, open_account, clock, community, "residente@example.com")
    with session_factory() as session:
        set_community_context(session, community)
        before = session.execute(
            text(
                "SELECT (SELECT count(*) FROM residents.person), "
                "(SELECT count(*) FROM residents.change_log)"
            )
        ).one()

    refused = register(client, admin, community, email="residente@example.com")

    assert refused.status_code == 409, refused.text
    with session_factory() as session:
        set_community_context(session, community)
        after = session.execute(
            text(
                "SELECT (SELECT count(*) FROM residents.person), "
                "(SELECT count(*) FROM residents.change_log)"
            )
        ).one()
    assert after == before  # the person was inserted, then rolled back with the refusal


def _staff_log(session_factory: sessionmaker[Session], community: UUID) -> list[Any]:
    with session_factory() as session:
        set_community_context(session, community)
        return list(
            session.execute(
                text(
                    "SELECT person_id, by_account, at FROM residents.change_log "
                    "WHERE action = 'staff_registered' ORDER BY at"
                )
            )
        )


def test_each_registration_is_logged_and_the_21st_within_an_hour_waits_for_a_place(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _ = _administered(session_factory, open_account, clock, auth_headers)
    first_at = clock.now()
    created = []
    for n in range(20):
        answer = register(  # a fresh token each time: the clock passes its 15 minutes
            client,
            auth_headers(BEA),
            community,
            document_number=f"7000{n:04d}",
            email=f"s{n}@example.com",
        )
        assert answer.status_code == 201, answer.text
        created.append(answer.json()["person_id"])
        clock.advance(timedelta(minutes=1))  # the oldest is 20 minutes old at the 21st

    late = {"document_number": "70009999", "email": "x@example.com"}
    refused = register(client, auth_headers(BEA), community, **late)
    clock.advance(timedelta(minutes=40))  # the oldest turns exactly one hour old
    admitted = register(client, auth_headers(BEA), community, **late)

    assert refused.status_code == 429, refused.text
    assert refused.headers["Retry-After"] == str(40 * 60)
    assert admitted.status_code == 201, admitted.text
    log = _staff_log(session_factory, community)
    assert [str(row.person_id) for row in log] == [*created, admitted.json()["person_id"]]
    assert log[0].at == first_at
    assert {row.by_account for row in log} == {_account(session_factory)}


def _account(session_factory: sessionmaker[Session]) -> UUID:
    with session_factory() as session:
        found: UUID = session.execute(
            text("SELECT id FROM identity.account WHERE email = :e"), {"e": BEA}
        ).scalar_one()
    return found


def test_while_another_registration_holds_the_lock_the_route_answers_409_and_writes_nothing(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(postgres_repositories, "ROLE_LOCK_TIMEOUT_MS", 200)
    community, admin = _administered(session_factory, open_account, clock, auth_headers)
    with session_factory() as holder:
        set_community_context(holder, community)
        PostgresChangeLog(holder).lock_staff(community)
        busy = register(client, admin, community)
        holder.rollback()

    assert busy.status_code == 409, busy.text
    assert busy.json() == {"detail": "Another staff registration is in progress"}
    assert _staff_log(session_factory, community) == []
    assert _person_count(session_factory, community) == 1  # only the administrator


def _person_count(session_factory: sessionmaker[Session], community: UUID) -> int:
    with session_factory() as session:
        set_community_context(session, community)
        found: int = session.execute(text("SELECT count(*) FROM residents.person")).scalar_one()
    return found


def test_a_refused_registration_does_not_take_a_place_in_the_hour(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = _administered(session_factory, open_account, clock, auth_headers)
    member(session_factory, open_account, clock, community, "residente@example.com")

    assert register(client, admin, community, email="residente@example.com").status_code == 409
    assert register(client, admin, community, document_number="x").status_code == 422
    assert _staff_log(session_factory, community) == []
