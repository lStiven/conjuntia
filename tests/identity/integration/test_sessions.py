"""Sessions over HTTP against PostgreSQL: the refresh cookie, its rotation, CSRF and logout."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from tests.conftest import WEB_ORIGIN

from mi_conjunto.identity.adapters.refresh_tokens import PostgresRefreshTokens
from mi_conjunto.identity.adapters.session_cookie import COOKIE_NAME, CSRF_HEADER, CSRF_VALUE
from mi_conjunto.identity.adapters.tables import AccountRow, RefreshTokenRow
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.identity.domain.login_policy import MAX_FAILURES_PER_EMAIL
from mi_conjunto.identity.domain.session import (
    IDLE_LIFETIME,
    MAX_LIFETIME,
    REUSE_GRACE,
    RefreshRecord,
)
from mi_conjunto.shared.api import ManualClock

PASSWORD = "correct horse battery staple"
SAME_SITE = {CSRF_HEADER: CSRF_VALUE, "Origin": WEB_ORIGIN}


def login(client: TestClient) -> Response:
    response = client.post(
        "/identity/token", json={"email": "ana@example.com", "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return response


def refresh(client: TestClient, token: str | None = None, **headers: str) -> Response:
    if token is not None:
        client.cookies.set(COOKIE_NAME, token, domain="testserver.local", path="/identity")
    return client.post("/identity/refresh", headers=headers or SAME_SITE)


def cookie_of(response: Response) -> str:
    token = response.cookies.get(COOKIE_NAME)
    assert token, response.headers.get("set-cookie")
    return token


def test_login_sets_an_httponly_strict_secure_cookie_only_for_identity(
    client: TestClient, open_account: Callable[..., AccountId]
) -> None:
    open_account()
    response = login(client)
    header = response.headers["set-cookie"].lower()
    assert header.startswith(f"{COOKIE_NAME}=")
    for attribute in ("httponly", "secure", "samesite=strict", "path=/identity"):
        assert attribute in header
    assert f"max-age={int(IDLE_LIFETIME.total_seconds())}" in header
    assert cookie_of(response) not in response.text  # never in the body


def test_only_the_hash_of_the_token_is_stored(
    client: TestClient,
    open_account: Callable[..., AccountId],
    session_factory: sessionmaker[Session],
) -> None:
    open_account()
    token = cookie_of(login(client))
    with session_factory() as session:
        stored = session.scalars(select(RefreshTokenRow.token_hash)).all()
    assert stored == [hashlib.sha256(token.encode()).digest()]


def test_refresh_rotates_the_cookie_and_answers_a_new_access_token(
    client: TestClient,
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    open_account()
    first = cookie_of(login(client))
    clock.advance(timedelta(minutes=20))  # the access token has expired

    response = refresh(client)

    assert response.status_code == 200, response.text
    assert response.json()["expires_in"] == 15 * 60
    second = cookie_of(response)
    assert second != first
    me = client.get(
        "/identity/me", headers={"Authorization": f"Bearer {response.json()['access_token']}"}
    )
    assert me.status_code == 200


def test_a_stolen_token_reused_after_the_grace_ends_the_whole_session(
    client: TestClient,
    open_account: Callable[..., AccountId],
    clock: ManualClock,
    session_factory: sessionmaker[Session],
) -> None:
    open_account()
    first = cookie_of(login(client))
    second = cookie_of(refresh(client))
    clock.advance(REUSE_GRACE + timedelta(seconds=1))

    reused = refresh(client, first)

    assert reused.status_code == 401
    assert f"{COOKIE_NAME}=" in reused.headers["set-cookie"]  # the cookie is removed
    assert refresh(client, second).status_code == 401  # the legitimate one is revoked too
    with session_factory() as session:
        revoked = session.scalars(select(RefreshTokenRow.revoked_at)).all()
    assert len(revoked) == 2 and all(revoked)


def test_within_the_grace_a_rotated_token_still_refreshes(
    client: TestClient, open_account: Callable[..., AccountId], clock: ManualClock
) -> None:
    open_account()
    first = cookie_of(login(client))
    refresh(client)
    clock.advance(REUSE_GRACE)
    assert refresh(client, first).status_code == 200  # a second tab


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": WEB_ORIGIN},  # no custom header
        {CSRF_HEADER: CSRF_VALUE},  # no origin
        {CSRF_HEADER: CSRF_VALUE, "Origin": "https://evil.example"},
        {CSRF_HEADER: "XMLHttpRequest", "Origin": WEB_ORIGIN},
    ],
)
@pytest.mark.parametrize("path", ["/identity/refresh", "/identity/logout"])
def test_cross_site_requests_are_refused_and_change_nothing(
    client: TestClient,
    open_account: Callable[..., AccountId],
    session_factory: sessionmaker[Session],
    headers: dict[str, str],
    path: str,
) -> None:
    open_account()
    login(client)
    response = client.post(path, headers=headers)
    assert response.status_code == 403
    with session_factory() as session:
        rows = session.scalars(select(RefreshTokenRow)).all()
    assert len(rows) == 1 and rows[0].rotated_at is None and rows[0].revoked_at is None


def test_without_a_cookie_there_is_no_session(client: TestClient) -> None:
    response = client.post("/identity/refresh", headers=SAME_SITE)
    assert response.status_code == 401
    assert response.json() == {"detail": "No valid session"}


def test_a_session_ends_after_7_idle_days(
    client: TestClient, open_account: Callable[..., AccountId], clock: ManualClock
) -> None:
    open_account()
    login(client)
    clock.advance(IDLE_LIFETIME)
    assert refresh(client).status_code == 401


def test_a_session_ends_30_days_after_the_login_even_if_used(
    client: TestClient, open_account: Callable[..., AccountId], clock: ManualClock
) -> None:
    open_account()
    login(client)
    for _ in range(4):  # used every 6 days: never idle for 7
        clock.advance(timedelta(days=6))
        assert refresh(client).status_code == 200
    clock.advance(MAX_LIFETIME - timedelta(days=24))  # day 30, only 6 days idle
    assert refresh(client).status_code == 401


def test_a_disabled_account_cannot_refresh(
    client: TestClient,
    open_account: Callable[..., AccountId],
    session_factory: sessionmaker[Session],
    clock: ManualClock,
) -> None:
    account = open_account()
    login(client)
    with session_factory.begin() as session:
        session.execute(
            update(AccountRow).where(AccountRow.id == account).values(disabled_at=clock.now())
        )
    assert refresh(client).status_code == 401
    with session_factory() as session:
        revoked = session.scalars(select(RefreshTokenRow.revoked_at)).all()
    assert revoked and all(revoked)  # the session is revoked in the database, not only refused


def test_logout_with_an_older_token_revokes_the_whole_family(
    client: TestClient,
    open_account: Callable[..., AccountId],
    session_factory: sessionmaker[Session],
) -> None:
    open_account()
    first = cookie_of(login(client))
    cookie_of(refresh(client))  # the family now has two tokens
    client.cookies.clear()
    client.cookies.set(COOKIE_NAME, first, domain="testserver.local", path="/identity")
    assert client.post("/identity/logout", headers=SAME_SITE).status_code == 204
    with session_factory() as session:
        revoked = session.scalars(select(RefreshTokenRow.revoked_at)).all()
    assert len(revoked) == 2 and all(revoked)


@pytest.mark.parametrize("password", ["wrong password!!", None])
def test_a_rejected_login_opens_no_session(
    client: TestClient,
    open_account: Callable[..., AccountId],
    session_factory: sessionmaker[Session],
    password: str | None,
) -> None:
    open_account()
    blocked = password is None
    if blocked:  # blocked by the rate limit: 429
        for _ in range(MAX_FAILURES_PER_EMAIL):
            client.post(
                "/identity/token", json={"email": "ana@example.com", "password": "wrong password!!"}
            )
        password = PASSWORD
    response = client.post(
        "/identity/token", json={"email": "ana@example.com", "password": password}
    )
    assert response.status_code == (429 if blocked else 401)
    assert COOKIE_NAME not in response.headers.get("set-cookie", "")
    with session_factory() as session:
        assert session.scalars(select(RefreshTokenRow)).all() == []


def test_the_first_token_of_a_session_is_its_lock(
    client: TestClient,
    open_account: Callable[..., AccountId],
    session_factory: sessionmaker[Session],
) -> None:
    open_account()
    login(client)
    refresh(client)
    with session_factory() as session:
        rows = session.scalars(select(RefreshTokenRow)).all()
    assert len(rows) == 2
    assert len({row.family_id for row in rows}) == 1  # one session
    assert [row.id == row.family_id for row in rows].count(True) == 1  # exactly one first token


def test_logout_ends_the_session_and_removes_the_cookie(
    client: TestClient, open_account: Callable[..., AccountId]
) -> None:
    open_account()
    token = cookie_of(login(client))
    response = client.post("/identity/logout", headers=SAME_SITE)
    assert response.status_code == 204
    assert f"{COOKIE_NAME}=" in response.headers["set-cookie"]
    assert "max-age=0" in response.headers["set-cookie"].lower()
    assert refresh(client, token).status_code == 401


def test_logout_without_a_session_still_answers_204(client: TestClient) -> None:
    assert client.post("/identity/logout", headers=SAME_SITE).status_code == 204


def test_postgres_refuses_a_token_whose_family_has_no_first_token(
    open_account: Callable[..., AccountId],
    session_factory: sessionmaker[Session],
    clock: ManualClock,
) -> None:
    """The session's lock is its first token (id == family_id); the database holds that, so
    no future caller can write a family the lock would not serialize."""
    account = open_account()
    now = clock.now()
    orphan = RefreshRecord(uuid4(), uuid4(), account, now, now + IDLE_LIFETIME, now + MAX_LIFETIME)
    with session_factory() as session, pytest.raises(IntegrityError, match="family"):
        PostgresRefreshTokens(session).add(orphan, b"\x01" * 32)


def test_a_forged_cookie_is_no_session_and_changes_nothing(
    client: TestClient,
    open_account: Callable[..., AccountId],
    session_factory: sessionmaker[Session],
) -> None:
    open_account()
    login(client)
    response = refresh(client, "forged-" + "x" * 40)
    assert response.status_code == 401
    assert response.json() == {"detail": "No valid session"}
    with session_factory() as session:
        rows = session.scalars(select(RefreshTokenRow)).all()
    assert len(rows) == 1 and rows[0].rotated_at is None and rows[0].revoked_at is None
