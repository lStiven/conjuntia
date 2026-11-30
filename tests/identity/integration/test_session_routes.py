"""Browser sessions over HTTP: the refresh cookie, its rotation, CSRF and logout."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from http.cookies import SimpleCookie

from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import text, update
from sqlalchemy.orm import Session, sessionmaker
from tests.conftest import PASSWORD, WEB_BASE_URL

from mi_conjunto.identity.adapters.tables import AccountRow
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.identity.domain.refresh_token import FAMILY_LIFETIME, GRACE, TOKEN_LIFETIME
from mi_conjunto.shared.api import ManualClock

ORIGIN = {"Origin": WEB_BASE_URL}


def login(client: TestClient) -> Response:
    return client.post("/identity/token", json={"email": "ana@example.com", "password": PASSWORD})


def cookie_of(response: Response) -> str:
    parsed: SimpleCookie = SimpleCookie()
    parsed.load(response.headers["set-cookie"])
    return parsed["refresh_token"].value


def refresh(
    client: TestClient, token: str | None, origin: dict[str, str] | None = None
) -> Response:
    headers = dict(ORIGIN if origin is None else origin)
    if token is not None:
        # Sent by hand: the cookie is `Secure`, so the test client does not send it over http.
        headers["Cookie"] = f"refresh_token={token}"
    return client.post("/identity/token/refresh", headers=headers)


def test_login_sets_a_refresh_cookie_scripts_cannot_read(
    client: TestClient, open_account: Callable[..., AccountId]
) -> None:
    open_account()

    response = login(client)

    assert response.status_code == 200
    header = response.headers["set-cookie"].lower()
    assert "httponly" in header
    assert "secure" in header
    assert "samesite=strict" in header
    assert "path=/identity" in header
    assert f"max-age={int(TOKEN_LIFETIME.total_seconds())}" in header
    assert cookie_of(response) not in response.text  # never in the body, only in the cookie


def test_a_failed_login_sets_no_cookie(
    client: TestClient, open_account: Callable[..., AccountId]
) -> None:
    open_account()
    response = client.post(
        "/identity/token", json={"email": "ana@example.com", "password": "wrong password!"}
    )
    assert response.status_code == 401
    assert "set-cookie" not in response.headers


def test_refreshing_gives_a_new_access_token_and_replaces_the_cookie(
    client: TestClient, open_account: Callable[..., AccountId], clock: ManualClock
) -> None:
    open_account()
    first = cookie_of(login(client))
    clock.advance(timedelta(minutes=20))  # the access token is long dead

    response = refresh(client, first)

    assert response.status_code == 200
    access = response.json()["access_token"]
    assert response.json()["expires_in"] == 15 * 60
    assert (
        client.get("/identity/me", headers={"Authorization": f"Bearer {access}"}).status_code == 200
    )
    assert cookie_of(response) != first


def test_the_replaced_cookie_cannot_be_used_again_after_the_grace(
    client: TestClient, open_account: Callable[..., AccountId], clock: ManualClock
) -> None:
    open_account()
    first = cookie_of(login(client))
    second = cookie_of(refresh(client, first))

    clock.advance(GRACE)
    assert refresh(client, first).status_code == 401

    # Presenting a copy ended the whole session, the owner's newest cookie included.
    assert refresh(client, second).status_code == 401


def test_a_double_click_within_the_grace_does_not_end_the_session(
    client: TestClient, open_account: Callable[..., AccountId], clock: ManualClock
) -> None:
    open_account()
    first = cookie_of(login(client))
    second = cookie_of(refresh(client, first))

    clock.advance(GRACE - timedelta(seconds=1))
    assert refresh(client, first).status_code == 401

    assert refresh(client, second).status_code == 200


def test_the_session_ends_after_7_days_without_use(
    client: TestClient, open_account: Callable[..., AccountId], clock: ManualClock
) -> None:
    open_account()
    token = cookie_of(login(client))
    clock.advance(TOKEN_LIFETIME)
    assert refresh(client, token).status_code == 401


def test_the_session_ends_30_days_after_login_even_if_used_daily(
    client: TestClient, open_account: Callable[..., AccountId], clock: ManualClock
) -> None:
    open_account()
    token = cookie_of(login(client))
    for _ in range(FAMILY_LIFETIME.days - 1):
        clock.advance(timedelta(days=1))
        response = refresh(client, token)
        assert response.status_code == 200
        token = cookie_of(response)

    clock.advance(timedelta(days=1))
    assert refresh(client, token).status_code == 401


def test_without_a_cookie_or_with_a_garbage_one_it_is_401(client: TestClient) -> None:
    assert refresh(client, None).status_code == 401
    assert refresh(client, "garbage").status_code == 401


def test_a_foreign_or_missing_origin_is_403_and_does_not_use_the_token(
    client: TestClient, open_account: Callable[..., AccountId]
) -> None:
    open_account()
    token = cookie_of(login(client))

    for origin in ({"Origin": "https://evil.example.com"}, {}):
        response = refresh(client, token, origin)
        assert response.status_code == 403
        assert response.json() == {"detail": "Origin not allowed"}
    assert refresh(client, token).status_code == 200  # still unused


def test_a_disabled_account_cannot_refresh(
    client: TestClient,
    open_account: Callable[..., AccountId],
    session_factory: sessionmaker[Session],
    clock: ManualClock,
) -> None:
    account_id = open_account()
    token = cookie_of(login(client))
    with session_factory.begin() as session:
        session.execute(
            update(AccountRow).where(AccountRow.id == account_id).values(disabled_at=clock.now())
        )
    assert refresh(client, token).status_code == 401


def test_logout_ends_the_session_and_clears_the_cookie(
    client: TestClient, open_account: Callable[..., AccountId]
) -> None:
    open_account()
    token = cookie_of(login(client))

    response = client.post(
        "/identity/logout", headers={**ORIGIN, "Cookie": f"refresh_token={token}"}
    )

    assert response.status_code == 204
    assert "max-age=0" in response.headers["set-cookie"].lower()
    assert refresh(client, token).status_code == 401


def test_logout_needs_the_web_origin_too(
    client: TestClient, open_account: Callable[..., AccountId]
) -> None:
    open_account()
    token = cookie_of(login(client))
    response = client.post("/identity/logout", headers={"Cookie": f"refresh_token={token}"})
    assert response.status_code == 403
    assert refresh(client, token).status_code == 200


def test_only_the_digest_of_a_token_is_stored(
    client: TestClient,
    open_account: Callable[..., AccountId],
    session_factory: sessionmaker[Session],
) -> None:
    open_account()
    token = cookie_of(login(client))
    with session_factory() as session:
        digests = session.execute(text("SELECT digest FROM identity.refresh_token")).scalars().all()
    assert len(digests) == 1
    assert token not in digests[0]
    assert len(digests[0]) == 64
