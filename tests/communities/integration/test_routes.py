"""POST /communities: only a platform administrator registers a community."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

from mi_conjunto.identity.domain.account import AccountId

COMMUNITY = {
    "name": "Torres del Parque",
    "nit": "900.123.456-8",
    "city": "Bogotá",
    "address": "Calle 26 # 5-60",
}


def test_a_platform_administrator_registers_a_community(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account(administrator=True)
    response = client.post("/communities", json=COMMUNITY, headers=auth_headers())
    assert response.status_code == 201
    body = response.json()
    assert body["nit"] == "900123456-8"
    assert body["created_at"] == "2026-03-01T15:00:00Z"


def test_anonymous_callers_get_401(client: TestClient) -> None:
    assert client.post("/communities", json=COMMUNITY).status_code == 401


def test_an_account_that_is_not_administrator_gets_403(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account()
    response = client.post("/communities", json=COMMUNITY, headers=auth_headers())
    assert response.status_code == 403


def test_a_repeated_nit_is_409_and_bad_data_is_422(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account(administrator=True)
    headers = auth_headers()
    assert client.post("/communities", json=COMMUNITY, headers=headers).status_code == 201

    repeated = client.post("/communities", json=COMMUNITY, headers=headers)
    assert repeated.status_code == 409

    wrong_check_digit = {**COMMUNITY, "nit": "900123456-0"}
    assert client.post("/communities", json=wrong_check_digit, headers=headers).status_code == 422
    blank_name = {**COMMUNITY, "nit": "800197268-4", "name": "  "}
    assert client.post("/communities", json=blank_name, headers=headers).status_code == 422
