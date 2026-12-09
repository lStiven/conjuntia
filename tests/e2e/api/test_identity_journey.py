"""Phase 2, J5-J7: an account opened by invitation, its sessions over the real cookie, and a
community administrator who is not a platform one.

The reuse of a rotated token after its 30-second grace (the whole family revoked) is proven in
`tests/identity/integration/test_sessions.py` with a manual clock; here it would need a fixed
31-second wait, which this suite does not use. What the real server adds is the cookie, the
headers and the revocation through logout.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from uuid import UUID

from httpx2 import Client
from sqlalchemy import text
from tests.e2e.conftest import Server
from tests.e2e.helpers import (
    PASSWORD,
    REFRESH_COOKIE,
    Community,
    Platform,
    bearer,
    expect,
    login,
    logout,
    refresh,
    refresh_cookie,
    unique_email,
)

from mi_conjunto.identity.adapters.invitation_tokens import InvitationTokens
from mi_conjunto.identity.domain.invitation import InvitationId

Builder = Callable[..., Community]


def test_j5_an_invitation_opens_one_account_once_and_the_person_logs_in(
    api: Client, server: Server, platform: Platform
) -> None:
    email = unique_email("j5")
    invited = expect(
        api.post(
            "/identity/invitations",
            headers=platform.headers,
            json={"email": email, "full_name": "Ana Invitada"},
        ),
        201,
    )
    token = InvitationTokens.from_secret(server.invitation_secret).issue(
        InvitationId(UUID(invited.json()["id"]))
    )

    activated = expect(
        api.post("/identity/invitations/activate", json={"token": token, "password": PASSWORD}),
        201,
    )
    second = api.post(
        "/identity/invitations/activate",
        json={"token": token, "password": "another strong password 9"},
    )
    logged = expect(login(api, email), 200)
    me = expect(api.get("/identity/me", headers=bearer(logged.json()["access_token"])), 200)

    assert activated.json()["email"] == email
    assert "password" not in activated.text
    assert second.status_code == 404  # used once; the second password never took
    assert login(api, email, "another strong password 9").status_code == 401
    assert me.json() == {
        "id": activated.json()["id"],
        "email": email,
        "full_name": "Ana Invitada",
        "is_platform_administrator": False,
    }


def test_j6_refresh_rotates_the_cookie_and_logout_ends_the_whole_session(
    api: Client, server: Server, platform_email: str
) -> None:
    origin = server.web_origin
    first = refresh_cookie(expect(login(api, platform_email), 200))

    renewed = expect(refresh(api, first, origin), 200)
    second = refresh_cookie(renewed)
    other_tab = expect(refresh(api, first, origin), 200)  # within the 30-second grace
    third = refresh_cookie(other_tab)
    me = api.get("/identity/me", headers=bearer(renewed.json()["access_token"]))
    out = logout(api, second, origin)

    assert len({first, second, third}) == 3
    assert 15 * 60 - 5 <= renewed.json()["expires_in"] <= 15 * 60  # seconds left, real clock
    assert me.status_code == 200
    assert out.status_code == 204
    assert f"{REFRESH_COOKIE}=" in out.headers["set-cookie"]  # the cookie is removed
    # Logout revoked the family: every token of that login is dead, also the other tab's.
    assert refresh(api, second, origin).status_code == 401
    assert refresh(api, third, origin).status_code == 401
    assert _family_unrevoked_tokens(server, third) == 0  # stored as revoked, not just refused


def _family_unrevoked_tokens(server: Server, token: str) -> int:
    """Tokens not revoked in the family of `token` (found by its SHA-256, as stored)."""
    digest = hashlib.sha256(token.encode()).digest()
    with server.owner_engine.connect() as connection:
        count: int = connection.execute(
            text(
                "SELECT count(*) FROM identity.refresh_token WHERE family_id = "
                "(SELECT family_id FROM identity.refresh_token WHERE token_hash = :h) "
                "AND revoked_at IS NULL"
            ),
            {"h": digest},
        ).scalar_one()
    return count


def test_j7_a_community_administrator_sees_only_its_community_and_holds_its_role(
    api: Client, community: Builder
) -> None:
    built = community(units=1, owners=0)
    community(units=1, owners=0)  # another community the administrator has nothing to do with

    me = expect(api.get("/identity/me", headers=built.admin.headers), 200)
    mine = expect(api.get("/me/communities", headers=built.admin.headers), 200)
    roles = expect(api.get(f"{built.base}/roles", headers=built.admin.headers), 200)
    assignments = expect(
        api.get(f"{built.base}/role-assignments", headers=built.admin.headers), 200
    )

    assert me.json()["is_platform_administrator"] is False
    assert [(c["community_id"], c["person_id"]) for c in mine.json()["communities"]] == [
        (str(built.id), str(built.admin.person_id))
    ]
    administrator = next(r for r in roles.json() if r["name"] == "administrator")
    assert administrator["system"] is True
    assert {(a["person_id"], a["role_id"]) for a in assignments.json()} >= {
        (str(built.admin.person_id), administrator["id"])
    }
