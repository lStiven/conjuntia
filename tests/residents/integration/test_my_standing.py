"""`GET /communities/{community_id}/me`: what the caller holds, for the web app's menu."""

from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .support import ADMIN, BEA, make_administrator, member, new_community, new_unit, people

CAI = "cai@example.com"
STAFF = {
    "community.configure",
    "units.manage",
    "events.convene",
    "reservations.approve",
    "service_requests.handle",
    "gatehouse.operate",
}


def test_an_owner_holds_no_permission_and_lists_their_unit(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    _, bea = member(session_factory, open_account, clock, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, unit, bea, ADMIN)

    response = client.get(f"/communities/{community}/me", headers=auth_headers(BEA))

    assert response.status_code == 200
    assert response.json() == {
        "person_id": str(bea),
        "is_platform_administrator": False,
        "read_only": False,
        "permissions": [],
        "relations": [{"unit_id": str(unit), "tower": "A", "number": "101", "kind": "owner"}],
        "temporary_pass_days": 1,
    }


def test_a_person_with_no_role_and_no_unit_is_not_let_in(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    member(session_factory, open_account, clock, community)

    response = client.get(f"/communities/{community}/me", headers=auth_headers(BEA))

    assert response.status_code == 404


def test_an_administrator_holds_every_staff_permission(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    _, bea = member(session_factory, open_account, clock, community)
    make_administrator(session_factory, clock, community, bea)

    response = client.get(f"/communities/{community}/me", headers=auth_headers(BEA))

    assert response.status_code == 200
    assert set(response.json()["permissions"]) == STAFF
    assert response.json()["is_platform_administrator"] is False


def test_an_account_outside_the_community_gets_404_and_a_stranger_gets_401(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    member(session_factory, open_account, clock, community)
    open_account(CAI)

    assert client.get(f"/communities/{community}/me", headers=auth_headers(CAI)).status_code == 404
    assert client.get(f"/communities/{community}/me").status_code == 401


def test_a_platform_administrator_holds_every_staff_permission_and_no_person(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    community = new_community(session_factory)
    open_account("root@example.com", administrator=True)

    response = client.get(f"/communities/{community}/me", headers=auth_headers("root@example.com"))

    assert response.status_code == 200
    assert response.json()["person_id"] is None
    assert response.json()["is_platform_administrator"] is True
    assert set(response.json()["permissions"]) == STAFF
    assert response.json()["relations"] == []


def test_a_member_of_one_community_cannot_read_their_standing_in_another(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    mine = new_community(session_factory)
    other = new_community(session_factory, nit="900123457-5")
    _, bea = member(session_factory, open_account, clock, mine)
    make_administrator(session_factory, clock, mine, bea)

    inside = client.get(f"/communities/{mine}/me", headers=auth_headers(BEA))
    outside = client.get(f"/communities/{other}/me", headers=auth_headers(BEA))
    missing = client.get(f"/communities/{uuid4()}/me", headers=auth_headers(BEA))

    assert inside.status_code == 200
    # An existing community that is not theirs answers exactly like one that does not exist.
    assert outside.status_code == missing.status_code == 404
    assert outside.json() == missing.json()


def test_a_person_with_a_role_and_a_unit_gets_both(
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
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, unit, bea, ADMIN)

    body = client.get(f"/communities/{community}/me", headers=auth_headers(BEA)).json()

    assert set(body["permissions"]) == STAFF
    assert body["relations"] == [
        {"unit_id": str(unit), "tower": "A", "number": "101", "kind": "owner"}
    ]


def test_the_pass_length_is_the_communitys_rule_for_a_resident_and_for_staff(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    _, bea = member(session_factory, open_account, clock, community)
    _, cai = member(session_factory, open_account, clock, community, CAI)
    make_administrator(session_factory, clock, community, bea)
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, unit, cai, ADMIN)
    open_account("root@example.com", administrator=True)
    changed = client.patch(
        f"/communities/{community}/rules",
        json={"temporary_pass_days": 2},
        headers=auth_headers(BEA),
    )
    assert changed.status_code == 200, changed.text

    for email in (CAI, BEA, "root@example.com"):
        body = client.get(f"/communities/{community}/me", headers=auth_headers(email)).json()
        assert body["temporary_pass_days"] == 2
