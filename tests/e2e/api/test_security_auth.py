"""Phase 3, S3-S7: authentication over the real server: bad tokens, a disabled account, brute
force at one address, the session cookie's attributes and CSRF on the cookie endpoints.

Budget: the login allows 20 failures per IP in 15 minutes, and the whole suite comes from
127.0.0.1. These tests spend 7 (S5); keep any new brute-force test small.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
from httpx2 import Client
from sqlalchemy import text
from tests.e2e.conftest import Server
from tests.e2e.helpers import (
    CSRF,
    REFRESH_COOKIE,
    Community,
    Platform,
    bearer,
    expect,
    invite_and_activate,
    login,
    logout,
    refresh,
    refresh_cookie,
    unique_email,
)

from mi_conjunto.settings import AuthSettings

Builder = Callable[..., Community]


def _token(secret: str, **claims: object) -> str:
    now = datetime.now(UTC)
    base: dict[str, object] = {
        "sub": str(uuid4()),
        "iss": "mi-conjunto",
        "iat": now,
        "exp": now + timedelta(minutes=15),
    }
    return jwt.encode({**base, **claims}, secret, algorithm="HS256")


def test_s3_a_missing_forged_expired_or_unsigned_token_is_401_with_www_authenticate(
    api: Client, community: Builder
) -> None:
    built = community(units=1, owners=0)
    secret = AuthSettings().jwt_secret.get_secret_value()  # pyright: ignore[reportCallIssue]
    me = expect(api.get("/identity/me", headers=built.admin.headers), 200).json()
    good = built.admin.headers["Authorization"].removeprefix("Bearer ")
    header, payload, signature = good.split(".")
    flipped = signature[:-2] + ("AA" if signature[-2:] != "AA" else "BB")
    unsigned = jwt.encode({"sub": me["id"], "iss": "mi-conjunto"}, key="", algorithm="none")
    bad = {
        "missing": {},
        "not a jwt": bearer("not-a-token"),
        "tampered signature": bearer(f"{header}.{payload}.{flipped}"),
        "another secret": bearer(_token("x" * 40, sub=me["id"])),
        "expired": bearer(
            _token(
                secret,
                sub=me["id"],
                iat=datetime.now(UTC) - timedelta(hours=1),
                exp=datetime.now(UTC) - timedelta(minutes=1),
            )
        ),
        "alg none": bearer(unsigned),
        "unknown account": bearer(_token(secret)),
        "another issuer": bearer(_token(secret, sub=me["id"], iss="someone-else")),
    }

    for case, headers in bad.items():
        for url in ("/identity/me", f"{built.base}/units"):
            answer = api.get(url, headers=headers)
            assert answer.status_code == 401, (case, url, answer.text)
            assert answer.headers.get("www-authenticate") == "Bearer", (case, url)
    # The control: a token made with the real secret for the real account works.
    # Built outside the assert: a failing assert prints its call arguments, the secret included.
    control = api.get("/identity/me", headers=bearer(_token(secret, sub=me["id"])))
    assert control.status_code == 200


def test_s4_a_disabled_account_stops_on_its_next_request_and_cannot_refresh(
    api: Client, server: Server, platform: Platform
) -> None:
    email = invite_and_activate(api, server.invitation_secret, platform, "Cuenta Deshabilitada")
    logged = expect(login(api, email), 200)
    headers = bearer(logged.json()["access_token"])
    cookie = refresh_cookie(logged)
    assert api.get("/identity/me", headers=headers).status_code == 200

    # No route disables an account yet: an operator does it in the database (owner role).
    with server.owner_engine.begin() as connection:
        connection.execute(
            text("UPDATE identity.account SET disabled_at = now() WHERE email = :e"), {"e": email}
        )

    assert api.get("/identity/me", headers=headers).status_code == 401  # same unexpired token
    assert refresh(api, cookie, server.web_origin).status_code == 401
    assert login(api, email).status_code == 401
    with server.owner_engine.connect() as connection:
        alive = connection.execute(
            text(
                "SELECT count(*) FROM identity.refresh_token t JOIN identity.account a "
                "ON a.id = t.account_id WHERE a.email = :e AND t.revoked_at IS NULL"
            ),
            {"e": email},
        ).scalar_one()
    assert alive == 0  # the refresh revoked the family


def test_s5_brute_force_at_one_address_stops_at_five_and_reveals_nothing(
    api: Client, server: Server, platform: Platform
) -> None:
    email = invite_and_activate(api, server.invitation_secret, platform, "Victima Fuerza Bruta")

    wrong = [login(api, email, f"wrong password number {n}") for n in range(5)]
    blocked = login(api, email, "wrong password number 6")
    even_right = login(api, email)
    unknown = login(api, unique_email("nobody"), "wrong password number 1")

    assert [r.status_code for r in wrong] == [401] * 5
    assert len({r.text for r in wrong}) == 1
    assert unknown.status_code == 401 and unknown.text == wrong[0].text  # no hint of who exists
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
    assert even_right.status_code == 429  # the right password does not get through either
    assert REFRESH_COOKIE not in even_right.cookies


def test_s6_the_refresh_cookie_is_httponly_secure_strict_and_never_in_the_body(
    api: Client, platform_email: str
) -> None:
    logged = expect(login(api, platform_email), 200)
    set_cookie = logged.headers["set-cookie"]
    attributes = {part.strip().split("=")[0].lower() for part in set_cookie.split(";")}
    cookie = refresh_cookie(logged)

    assert set_cookie.startswith(f"{REFRESH_COOKIE}=")
    assert {"httponly", "secure", "samesite", "path"} <= attributes
    assert "samesite=strict" in set_cookie.lower()
    assert "path=/identity" in set_cookie.lower()
    assert cookie not in logged.text
    assert set(logged.json()) == {"access_token", "token_type", "expires_in"}


def test_s7_cookie_endpoints_refuse_cross_site_calls_and_change_nothing(
    api: Client, server: Server, platform_email: str
) -> None:
    origin = server.web_origin
    cookie = refresh_cookie(expect(login(api, platform_email), 200))
    jar = {"Cookie": f"{REFRESH_COOKIE}={cookie}"}
    cross_site = {  # labelled: a failure names the case, never prints the live cookie
        "no custom header": {**jar, "Origin": origin},
        "no origin": {**jar, **CSRF},
        "foreign origin": {**jar, **CSRF, "Origin": "https://evil.example"},
        "other header value": {**jar, "X-Requested-With": "XMLHttpRequest", "Origin": origin},
    }

    for case, headers in cross_site.items():
        refreshed = api.post("/identity/refresh", headers=headers).status_code
        logged_out = api.post("/identity/logout", headers=headers).status_code
        assert (refreshed, logged_out) == (403, 403), case

    # Nothing was rotated or revoked: the very first cookie still refreshes, once.
    assert refresh(api, cookie, origin).status_code == 200
    assert logout(api, cookie, origin).status_code == 204
