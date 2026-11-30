"""Invitations over HTTP, against PostgreSQL: invite, the email job, activate, once only."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.conftest import INVITATION_TOKENS, PASSWORD

from mi_conjunto.identity.api import INVITATION_EMAIL
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.identity.domain.invitation import VALIDITY
from mi_conjunto.shared.api import ManualClock

NEW_PASSWORD = "another long password 123"


def invite(client: TestClient, headers: dict[str, str], email: str = "bea@example.com") -> Response:
    return client.post(
        "/identity/invitations", json={"email": email, "full_name": "Bea Ruiz"}, headers=headers
    )


def token_of(response_body: dict[str, Any]) -> str:
    return INVITATION_TOKENS.issue(UUID(response_body["id"]))  # type: ignore[arg-type]


def activate(client: TestClient, token: str, password: str = NEW_PASSWORD) -> Any:
    return client.post(
        "/identity/invitations/activate", json={"token": token, "password": password}
    )


def jobs(session_factory: sessionmaker[Session]) -> list[dict[str, Any]]:
    with session_factory() as session:  # no community: only global jobs are visible
        rows = session.execute(
            text("SELECT kind, payload, community_id FROM shared.job ORDER BY created_at")
        ).all()
    return [dict(row._mapping) for row in rows]


def test_an_administrator_invites_and_the_email_is_queued_as_a_global_job(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
    session_factory: sessionmaker[Session],
) -> None:
    open_account(administrator=True)

    response = invite(client, auth_headers())

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "bea@example.com"
    assert body["expires_at"] == (clock.now() + VALIDITY).isoformat().replace("+00:00", "Z")
    [job] = jobs(session_factory)
    assert job == {
        "kind": INVITATION_EMAIL,
        "payload": {"invitation_id": body["id"]},  # the id only: no token, no address
        "community_id": None,
    }


def test_inviting_requires_a_platform_administrator(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    session_factory: sessionmaker[Session],
) -> None:
    open_account()  # an ordinary account

    assert invite(client, auth_headers()).status_code == 403
    assert client.post("/identity/invitations", json={}).status_code == 401
    assert jobs(session_factory) == []


def test_inviting_an_address_that_has_an_account_is_409_and_queues_nothing(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    session_factory: sessionmaker[Session],
) -> None:
    open_account(administrator=True)

    response = invite(client, auth_headers(), email="Ana@Example.com")

    assert response.status_code == 409
    assert jobs(session_factory) == []


def test_an_invalid_email_or_name_is_422(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account(administrator=True)
    headers = auth_headers()
    assert invite(client, headers, email="not-an-email").status_code == 422
    blank = client.post(
        "/identity/invitations", json={"email": "bea@example.com", "full_name": ""}, headers=headers
    )
    assert blank.status_code == 422


def test_activating_opens_the_account_and_the_person_can_log_in(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account(administrator=True)
    invited = invite(client, auth_headers()).json()

    response = activate(client, token_of(invited))

    assert response.status_code == 201
    assert response.json()["email"] == "bea@example.com"
    assert response.json()["full_name"] == "Bea Ruiz"
    assert "password" not in response.text
    login = client.post(
        "/identity/token", json={"email": "bea@example.com", "password": NEW_PASSWORD}
    )
    assert login.status_code == 200


def test_an_invitation_works_once(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account(administrator=True)
    token = token_of(invite(client, auth_headers()).json())

    assert activate(client, token).status_code == 201
    second = activate(client, token, "yet another password 9")

    assert second.status_code == 404
    login = client.post(
        "/identity/token", json={"email": "bea@example.com", "password": "yet another password 9"}
    )
    assert login.status_code == 401  # the second password never took


def test_a_new_invitation_replaces_the_previous_one(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account(administrator=True)
    headers = auth_headers()
    old = token_of(invite(client, headers).json())
    new = token_of(invite(client, headers).json())

    assert activate(client, old).status_code == 404
    assert activate(client, new).status_code == 201


def test_an_invitation_is_still_valid_one_second_before_72_hours(
    client: TestClient,
    clock: ManualClock,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account(administrator=True)
    token = token_of(invite(client, auth_headers()).json())

    clock.advance(VALIDITY - timedelta(seconds=1))

    assert activate(client, token).status_code == 201


def test_an_invitation_expires_at_72_hours(
    client: TestClient,
    clock: ManualClock,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account(administrator=True)
    token = token_of(invite(client, auth_headers()).json())

    clock.advance(VALIDITY)

    assert activate(client, token).status_code == 404


def test_a_name_of_only_whitespace_is_422(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    session_factory: sessionmaker[Session],
) -> None:
    open_account(administrator=True)
    response = client.post(
        "/identity/invitations",
        json={"email": "bea@example.com", "full_name": "   "},
        headers=auth_headers(),
    )
    assert response.status_code == 422
    assert jobs(session_factory) == []


def test_a_weak_password_is_422_and_the_invitation_stays_usable(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account(administrator=True)
    token = token_of(invite(client, auth_headers()).json())

    weak = activate(client, token, "short")

    assert weak.status_code == 422
    assert "short" not in weak.text
    assert activate(client, token).status_code == 201


def test_a_forged_or_malformed_token_is_404_and_reveals_nothing(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account(administrator=True)
    real = token_of(invite(client, auth_headers()).json())
    forged = real.split(".")[0] + "." + "A" * 43

    for token in (forged, "garbage", ""):
        response = activate(client, token)
        assert response.status_code == 404
        assert response.json() == {"detail": "Invitation not found"}


def test_an_address_that_got_an_account_after_the_invitation_is_409_and_stays_unused(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    session_factory: sessionmaker[Session],
) -> None:
    open_account(administrator=True)
    token = token_of(invite(client, auth_headers()).json())
    open_account("bea@example.com", PASSWORD)  # the same person registered another way

    assert activate(client, token).status_code == 409
    with session_factory() as session:
        used = session.execute(text("SELECT used_at FROM identity.invitation")).scalar_one()
    assert used is None  # the invitation was not consumed by the failed attempt


@pytest.mark.parametrize(("token", "password"), [("a" * 129, NEW_PASSWORD), ("a" * 76, "p" * 129)])
def test_an_oversized_activation_is_refused_before_it_is_read(
    client: TestClient, token: str, password: str
) -> None:
    assert activate(client, token, password).status_code == 422
