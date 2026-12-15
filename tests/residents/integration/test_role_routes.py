"""Roles, assignments and the first administrator over HTTP, against PostgreSQL (M8.2c)."""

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
from mi_conjunto.residents.adapters.postgres_repositories import PostgresRoleRepository
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.roles import RoleId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock, local_date

from .support import BEA, make_administrator, member, new_community

CAI = "cai@example.com"
ROOT = "root@example.com"
PERSON = {
    "full_name": "Bea Ruiz",
    "document_type": "CC",
    "document_number": "1.234.567",
    "email": BEA,
}


def first_admin(client: TestClient, headers: dict[str, str], community: UUID, **over: Any) -> Any:
    return client.post(
        f"/communities/{community}/administrators", json={**PERSON, **over}, headers=headers
    )


def roles_of(client: TestClient, headers: dict[str, str], community: UUID) -> dict[str, Any]:
    response = client.get(f"/communities/{community}/roles", headers=headers)
    assert response.status_code == 200, response.text
    return {role["name"]: role for role in response.json()}


def test_the_platform_names_the_first_administrator_who_then_runs_the_community(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    community = new_community(session_factory)
    open_account(ROOT, administrator=True)
    open_account(BEA)

    created = first_admin(client, auth_headers(ROOT), community)

    assert created.status_code == 201
    roles = roles_of(client, auth_headers(BEA), community)
    assert set(roles) == {"administrator", "guard"}
    assert sorted(roles["administrator"]["permissions"]) == sorted(p.value for p in Permission)
    assignments = client.get(
        f"/communities/{community}/role-assignments", headers=auth_headers(BEA)
    )
    [only] = assignments.json()
    assert only["id"] == created.json()["assignment_id"]
    assert only["person_id"] == created.json()["person_id"]
    assert only["valid_until"] is None  # an administrator is permanent


def test_the_first_administrator_needs_an_account_and_leaves_nothing_behind_without_one(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    community = new_community(session_factory)
    open_account(ROOT, administrator=True)

    refused = first_admin(client, auth_headers(ROOT), community)

    assert refused.status_code == 409
    assert "invite" in refused.json()["detail"]
    with session_factory() as session:
        set_community_context(session, community)
        assert session.execute(text("SELECT count(*) FROM residents.person")).scalar_one() == 0
        assert session.execute(text("SELECT count(*) FROM residents.role")).scalar_one() == 0


def test_the_first_administrator_is_the_platforms_alone_and_answers_the_usual_errors(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    open_account(ROOT, administrator=True)
    _, bea = member(session_factory, open_account, clock, community)
    make_administrator(session_factory, clock, community, bea)
    open_account(CAI)
    root = auth_headers(ROOT)

    assert first_admin(client, {}, community).status_code == 401
    # Not even a community's own administrator names administrators this way.
    assert first_admin(client, auth_headers(BEA), community, email=CAI).status_code == 403
    assert first_admin(client, root, uuid4(), email=CAI).status_code == 404
    assert first_admin(client, root, community, email="no-address").status_code == 422
    assert first_admin(client, root, community, document_number="x").status_code == 422
    assert (
        first_admin(client, root, community, email=CAI, document_number="9999999").status_code
        == 201
    )
    taken = first_admin(client, root, community, email=CAI, document_number="9999999")
    assert taken.status_code == 409


def test_the_platform_never_names_its_own_account_administrator(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    # Author, 2026-12-15: the platform may still name administrators (to rescue a community
    # whose administrators lost their accounts), but never itself, which would let it write
    # without the platform mark in a community that runs itself.
    community = new_community(session_factory)
    open_account(ROOT, administrator=True)

    refused = first_admin(client, auth_headers(ROOT), community, email=ROOT)

    assert refused.status_code == 403
    with session_factory() as session:
        set_community_context(session, community)
        assert session.execute(text("SELECT count(*) FROM residents.person")).scalar_one() == 0
        assert (
            session.execute(text("SELECT count(*) FROM residents.role_assignment")).scalar_one()
            == 0
        )


def test_the_platform_never_assigns_a_role_to_its_own_person(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    # Before the community has an administrator the platform holds every permission, and its
    # grantor has no person: "nobody assigns a role to themselves" is judged by account too
    # (security review, 2026-12-15), or the platform would give itself a role and later write
    # with it, unmarked, once the community runs itself.
    community = new_community(session_factory)
    open_account(ROOT, administrator=True)
    root = auth_headers(ROOT)
    staff = client.post(
        f"/communities/{community}/staff",
        json={**PERSON, "email": ROOT, "document_number": "7777777"},
        headers=root,
    )
    assert staff.status_code == 201, staff.text
    role = client.post(
        f"/communities/{community}/roles",
        json={"name": "Todo", "permissions": [p.value for p in Permission]},
        headers=root,
    )
    assert role.status_code == 201, role.text

    refused = client.post(
        f"/communities/{community}/role-assignments",
        json={"person_id": staff.json()["person_id"], "role_id": role.json()["id"]},
        headers=root,
    )

    assert refused.status_code == 403
    assert client.get(f"/communities/{community}/role-assignments", headers=root).json() == []


def test_an_administrator_creates_a_role_and_assigns_it_until_the_end_of_a_day(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    _, bea = member(session_factory, open_account, clock, community)
    _, cai = member(session_factory, open_account, clock, community, CAI)
    make_administrator(session_factory, clock, community, bea)
    headers = auth_headers(BEA)

    role = client.post(
        f"/communities/{community}/roles",
        json={"name": "Tesorería", "permissions": ["units.manage"]},
        headers=headers,
    )
    assert role.status_code == 201
    assert role.json()["system"] is False
    duplicate = client.post(
        f"/communities/{community}/roles",
        json={"name": "TESORERÍA", "permissions": ["units.manage"]},
        headers=headers,
    )
    assert duplicate.status_code == 409
    last_day = local_date(clock.now() + timedelta(days=3))

    assigned = client.post(
        f"/communities/{community}/role-assignments",
        json={"person_id": str(cai), "role_id": role.json()["id"], "until": last_day.isoformat()},
        headers=headers,
    )

    assert assigned.status_code == 201
    assert assigned.json()["valid_until"].startswith(str(last_day + timedelta(days=1)))
    # Bogotá is UTC-5: the end of that day is 05:00 UTC the next day.
    assert assigned.json()["valid_until"].startswith(f"{last_day + timedelta(days=1)}T05:00:00")
    cai_may = client.get(f"/communities/{community}/roles", headers=auth_headers(CAI))
    assert cai_may.status_code == 403  # units.manage is not community.configure
    clock.advance(timedelta(days=4))
    assert (
        client.get(f"/communities/{community}/roles", headers=auth_headers(CAI)).status_code == 404
    )


def test_the_guards_of_roles_answer_403_422_404_and_409(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community, other = new_community(session_factory), new_community(session_factory, "800197268-4")
    _, bea = member(session_factory, open_account, clock, community)
    _, cai = member(session_factory, open_account, clock, community, CAI)
    make_administrator(session_factory, clock, community, bea)
    headers = auth_headers(BEA)
    base = f"/communities/{community}"
    admin_role = roles_of(client, headers, community)["administrator"]["id"]

    # Nobody assigns a role to themselves; a role of another community or person is unknown.
    own = client.post(
        f"{base}/role-assignments",
        json={"person_id": str(bea), "role_id": admin_role},
        headers=headers,
    )
    unknown = client.post(
        f"{base}/role-assignments",
        json={"person_id": str(uuid4()), "role_id": admin_role},
        headers=headers,
    )
    system_name = client.post(
        f"{base}/roles", json={"name": "Guard", "permissions": ["units.manage"]}, headers=headers
    )
    no_permissions = client.post(
        f"{base}/roles", json={"name": "Vacío", "permissions": []}, headers=headers
    )
    unknown_permission = client.post(
        f"{base}/roles", json={"name": "X", "permissions": ["nope"]}, headers=headers
    )
    permanent_only = client.post(
        f"{base}/role-assignments",
        json={"person_id": str(cai), "role_id": admin_role, "until": "2030-01-01"},
        headers=headers,
    )
    other_community = client.get(f"/communities/{other}/roles", headers=headers)

    assert own.status_code == 403
    assert unknown.status_code == 404
    assert system_name.status_code == 422
    assert no_permissions.status_code == 422
    assert unknown_permission.status_code == 422
    assert permanent_only.status_code == 422
    assert other_community.status_code == 404


def test_ending_assignments_keeps_an_administrator_and_takes_effect_at_once(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    _, bea = member(session_factory, open_account, clock, community)
    _, cai = member(session_factory, open_account, clock, community, CAI)
    make_administrator(session_factory, clock, community, bea)
    base = f"/communities/{community}"
    bea_headers = auth_headers(BEA)
    admin_role = roles_of(client, bea_headers, community)["administrator"]["id"]
    second = client.post(
        f"{base}/role-assignments",
        json={"person_id": str(cai), "role_id": admin_role},
        headers=bea_headers,
    ).json()["id"]
    [first] = [
        a["id"]
        for a in client.get(f"{base}/role-assignments", headers=bea_headers).json()
        if a["person_id"] == str(bea)
    ]

    ended = client.post(f"{base}/role-assignments/{second}/end", headers=bea_headers)
    assert ended.status_code == 200 and ended.json()["valid_until"] is not None
    assert client.get(f"{base}/roles", headers=auth_headers(CAI)).status_code == 404  # at once
    last = client.post(f"{base}/role-assignments/{first}/end", headers=bea_headers)
    assert last.status_code == 409  # the community keeps an administrator
    assert (
        client.post(f"{base}/role-assignments/{uuid4()}/end", headers=bea_headers).status_code
        == 404
    )


def test_a_delegate_cannot_end_an_assignment_of_a_role_with_permissions_they_do_not_hold(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    """A delegate with only `community.configure` answers 403 when ending someone's
    `units.manage` assignment, and the assignment stays in force (author, 2026-12-08)."""
    community = new_community(session_factory)
    _, bea = member(session_factory, open_account, clock, community)
    _, cai = member(session_factory, open_account, clock, community, CAI)
    _, dan = member(session_factory, open_account, clock, community, "dan@example.com")
    make_administrator(session_factory, clock, community, bea)
    base = f"/communities/{community}"
    boss = auth_headers(BEA)

    def create(name: str, permission: str) -> str:
        made = client.post(
            f"{base}/roles", json={"name": name, "permissions": [permission]}, headers=boss
        )
        assert made.status_code == 201, made.text
        return made.json()["id"]

    def assign(person: UUID, role: str) -> str:
        done = client.post(
            f"{base}/role-assignments",
            json={"person_id": str(person), "role_id": role},
            headers=boss,
        )
        assert done.status_code == 201, done.text
        return done.json()["id"]

    assign(cai, create("Configurador", "community.configure"))
    staff = assign(dan, create("Gestor", "units.manage"))

    refused = client.post(f"{base}/role-assignments/{staff}/end", headers=auth_headers(CAI))

    assert refused.status_code == 403
    assert "may grant" in refused.json()["detail"]
    in_force = client.get(f"{base}/role-assignments", headers=boss).json()
    assert staff in {a["id"] for a in in_force}  # still in force
    # Someone who may grant it (the administrator) ends it.
    assert client.post(f"{base}/role-assignments/{staff}/end", headers=boss).status_code == 200


def test_only_an_administrator_assigns_the_administrator_role(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    _, bea = member(session_factory, open_account, clock, community)
    _, cai = member(session_factory, open_account, clock, community, CAI)
    _, dan = member(session_factory, open_account, clock, community, "dan@example.com")
    make_administrator(session_factory, clock, community, bea)
    base = f"/communities/{community}"
    bea_headers = auth_headers(BEA)
    roles = roles_of(client, bea_headers, community)
    configurer = client.post(
        f"{base}/roles",
        json={"name": "Configuración", "permissions": ["community.configure"]},
        headers=bea_headers,
    ).json()["id"]
    client.post(
        f"{base}/role-assignments",
        json={"person_id": str(cai), "role_id": configurer},
        headers=bea_headers,
    )

    attempt = client.post(
        f"{base}/role-assignments",
        json={"person_id": str(dan), "role_id": roles["administrator"]["id"]},
        headers=auth_headers(CAI),
    )

    assert attempt.status_code == 403


def test_a_role_is_invisible_to_another_community(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    mine, other = new_community(session_factory), new_community(session_factory, "800197268-4")
    _, bea = member(session_factory, open_account, clock, mine)
    open_account(ROOT, administrator=True)
    make_administrator(session_factory, clock, mine, bea)
    other_role = roles_of(client, auth_headers(ROOT), other)  # the platform seeds nothing: empty
    assert other_role == {}
    mine_role = roles_of(client, auth_headers(BEA), mine)["guard"]["id"]

    stray = client.post(
        f"/communities/{other}/role-assignments",
        json={"person_id": str(bea), "role_id": mine_role},
        headers=auth_headers(ROOT),
    )

    assert stray.status_code == 404
    assert CommunityId(other) != CommunityId(mine)


def test_assigning_a_role_that_is_being_changed_answers_409_not_500(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Assigning takes the role's lock; when another change holds it past the wait, the route
    answers 409 like ending an assignment does."""
    monkeypatch.setattr(postgres_repositories, "ROLE_LOCK_TIMEOUT_MS", 200)
    community = new_community(session_factory)
    _, bea = member(session_factory, open_account, clock, community)
    _, cai = member(session_factory, open_account, clock, community, CAI)
    make_administrator(session_factory, clock, community, bea)
    headers = auth_headers(BEA)
    role = client.post(
        f"/communities/{community}/roles",
        json={"name": "Tesorería", "permissions": ["units.manage"]},
        headers=headers,
    ).json()["id"]

    with session_factory() as holder:
        set_community_context(holder, community)
        assert PostgresRoleRepository(holder).lock(community, RoleId(UUID(role)))
        busy = client.post(
            f"/communities/{community}/role-assignments",
            json={"person_id": str(cai), "role_id": role},
            headers=headers,
        )
        holder.rollback()

    assert busy.status_code == 409
