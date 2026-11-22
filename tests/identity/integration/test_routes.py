"""Identity over HTTP: login, the current account and the rate limit."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.identity.adapters.tables import AccountRow
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.identity.domain.login_policy import MAX_FAILURES_PER_EMAIL
from mi_conjunto.shared.api import ManualClock

PASSWORD = "correct horse battery staple"


def login(client: TestClient, password: str = PASSWORD, email: str = "ana@example.com") -> Response:
    return client.post("/identity/token", json={"email": email, "password": password})


def test_login_returns_a_bearer_token_for_15_minutes(
    client: TestClient, open_account: Callable[..., AccountId]
) -> None:
    open_account()
    response = login(client)
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 15 * 60


def test_me_answers_who_the_token_belongs_to(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    account_id = open_account(administrator=True)
    response = client.get("/identity/me", headers=auth_headers())
    assert response.status_code == 200
    assert response.json() == {
        "id": str(account_id),
        "email": "ana@example.com",
        "full_name": "Ana Gómez",
        "is_platform_administrator": True,
    }


@pytest.mark.parametrize(
    ("email", "password"),
    [("ana@example.com", "wrong password!"), ("nobody@example.com", PASSWORD)],
    ids=["wrong-password", "unknown-email"],
)
def test_wrong_credentials_get_one_and_the_same_401(
    client: TestClient, open_account: Callable[..., AccountId], email: str, password: str
) -> None:
    open_account()
    response = login(client, password, email)
    assert response.status_code == 401
    assert response.json() == {"detail": "Wrong email or password"}
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_a_malformed_email_is_a_validation_error(client: TestClient) -> None:
    assert login(client, email="not-an-email").status_code == 422


def test_after_too_many_failures_even_the_right_password_gets_429(
    client: TestClient, open_account: Callable[..., AccountId]
) -> None:
    open_account()
    for _ in range(MAX_FAILURES_PER_EMAIL):
        assert login(client, "wrong password!").status_code == 401

    response = login(client)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == str(15 * 60)


def test_without_a_token_me_is_401(client: TestClient) -> None:
    response = client.get("/identity/me")
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_a_garbage_token_is_401(client: TestClient) -> None:
    response = client.get("/identity/me", headers={"Authorization": "Bearer nope"})
    assert response.status_code == 401


def test_the_token_stops_working_after_15_minutes(
    client: TestClient,
    clock: ManualClock,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account()
    headers = auth_headers()
    clock.advance(timedelta(minutes=15))
    assert client.get("/identity/me", headers=headers).status_code == 401


def test_disabling_an_account_stops_a_token_that_has_not_expired(
    client: TestClient,
    clock: ManualClock,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    account_id = open_account()
    headers = auth_headers()
    with session_factory.begin() as session:
        session.execute(
            update(AccountRow).where(AccountRow.id == account_id).values(disabled_at=clock.now())
        )
    assert client.get("/identity/me", headers=headers).status_code == 401


def test_a_rejected_login_never_echoes_the_password(client: TestClient) -> None:
    response = client.post("/identity/token", json={"password": PASSWORD})
    assert response.status_code == 422
    assert PASSWORD not in response.text
