"""GET /communities: platform administrators list every community; nobody else does."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from tests.residents.integration.support import (
    BEA,
    make_administrator,
    member,
    new_community,
)

from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.api import ManualClock


def register(client: TestClient, headers: dict[str, str], name: str, nit: str) -> UUID:
    body = {"name": name, "nit": nit, "city": "Bogotá", "address": "Calle 1"}
    response = client.post("/communities", json=body, headers=headers)
    assert response.status_code == 201
    return UUID(response.json()["id"])


def test_a_platform_administrator_sees_every_community_ordered_by_name_then_id(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account(administrator=True)
    admin = auth_headers()
    torres = register(client, admin, "Torres", "900123456-8")
    alameda = register(client, admin, "Alameda", "800197268-4")
    twin = register(client, admin, "Torres", "900555444-3")

    response = client.get("/communities", headers=admin)

    assert response.status_code == 200
    body = response.json()
    assert list(body) == ["communities"]
    first, *tied = body["communities"]
    assert first["id"] == str(alameda)
    assert [c["id"] for c in tied] == sorted([str(torres), str(twin)])
    assert set(first) == {"id", "name", "nit", "city", "address", "created_at"}
    assert first["nit"] == "800197268-4"
    assert first["created_at"] == "2026-03-01T15:00:00Z"


def test_a_platform_with_no_communities_answers_an_empty_list(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account(administrator=True)
    response = client.get("/communities", headers=auth_headers())
    assert (response.status_code, response.json()) == (200, {"communities": []})


def test_an_ordinary_account_gets_403_and_anonymous_callers_401(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account()
    assert client.get("/communities", headers=auth_headers()).status_code == 403
    assert client.get("/communities").status_code == 401


def test_a_community_administrator_is_not_a_platform_administrator(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    _, bea = member(session_factory, open_account, clock, community)
    make_administrator(session_factory, clock, community, bea)

    response = client.get("/communities", headers=auth_headers(BEA))

    assert response.status_code == 403
    assert response.json() == {"detail": "Platform administrators only"}
