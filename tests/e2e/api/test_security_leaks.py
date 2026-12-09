"""Phase 3, S12, S14, S15: the database roles the real server runs as, and what it prints and
answers when things go wrong: never a password, token, hash, document or stack trace."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from httpx2 import Client, Response
from sqlalchemy import create_engine, text
from tests.e2e.conftest import Server
from tests.e2e.helpers import (
    Community,
    Platform,
    expect,
    invite_and_activate,
    login,
    person_data,
    refresh,
    refresh_cookie,
    unique_email,
)

from mi_conjunto.identity.adapters.invitation_tokens import InvitationTokens
from mi_conjunto.identity.domain.invitation import InvitationId

Builder = Callable[..., Community]
TRACE_MARKERS = ("Traceback", "psycopg", "sqlalchemy", "SELECT ", "INSERT ", 'File "')


def test_s12_the_api_runs_as_a_role_that_cannot_bypass_rls_and_sees_nothing_without_context(
    server: Server, community: Builder
) -> None:
    community(units=2, owners=0)
    app_user = server.app_url.username

    with server.owner_engine.connect() as connection:
        role = connection.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = :r"),
            {"r": app_user},
        ).one()
        owner_sees = connection.execute(text("SELECT count(*) FROM communities.unit")).scalar_one()
    engine = create_engine(server.app_url)
    try:
        with engine.connect() as connection:  # no community context set
            app_sees = connection.execute(
                text("SELECT count(*) FROM communities.unit")
            ).scalar_one()
            people = connection.execute(text("SELECT count(*) FROM residents.person")).scalar_one()
    finally:
        engine.dispose()

    assert (role.rolsuper, role.rolbypassrls) == (False, False)
    assert owner_sees >= 2
    assert (app_sees, people) == (0, 0)


def test_s14_s15_secrets_never_reach_the_log_and_errors_never_show_internals(
    api: Client,
    server: Server,
    platform: Platform,
    community: Builder,
    captured_logs: Callable[[], str],
) -> None:
    built = community(units=1, owners=0)
    secret_password = "my very secret password 1234"
    email = invite_and_activate(api, server.invitation_secret, platform, "Persona Fugas")
    logged = expect(login(api, email), 200)
    access, cookie = logged.json()["access_token"], refresh_cookie(logged)
    document = person_data(None)["document_number"]
    assert isinstance(document, str)
    forged = InvitationTokens.from_secret(server.invitation_secret).issue(InvitationId(UUID(int=7)))
    errors: list[Response] = [
        login(api, email, secret_password),
        api.post("/identity/invitations/activate", json={"token": forged, "password": "x"}),
        api.post(
            "/identity/invitations/activate",
            json={"token": forged, "password": secret_password},
        ),
        api.post(
            f"{built.base}/units/{built.units[0]}/owners",
            headers=built.admin.headers,
            json={"person": {**person_data(None), "document_number": document}},
        ),  # an adult without an email: 422
        api.post(
            f"{built.base}/units/{built.units[0]}/owners",
            headers=built.admin.headers,
            json={"person": {**person_data(unique_email()), "full_name": "Nula\x00"}},
        ),  # NUL: refused by the driver, answered 422
        api.get("/identity/me", headers={"Authorization": f"Bearer {access}x"}),
        api.post("/identity/refresh", headers={"Cookie": f"mc_refresh={cookie}"}),  # no CSRF
    ]
    expect(refresh(api, cookie, server.web_origin), 200)

    assert all(400 <= r.status_code < 500 for r in errors), [r.status_code for r in errors]
    # Leaks are reported by label: an assert comparing the values would print the secret itself
    # (and the whole log) when it fails.
    secrets = {
        "password": secret_password,
        "access token": access,
        "refresh cookie": cookie,
        "document": document,
        "invitation token": forged,
    }
    in_answers = sorted(
        {label for r in errors for label, value in secrets.items() if value in r.text}
    )
    traces = sorted({m for r in errors for m in TRACE_MARKERS if m in r.text})
    printed = captured_logs()
    in_log = sorted(
        label
        for label, value in {**secrets, "password hash": "$argon2"}.items()
        if value in printed
    )

    assert in_answers == [], f"secrets in the answers: {in_answers}"
    assert traces == [], f"internals in the answers: {traces}"
    assert printed, "the server printed nothing: the capture is broken"
    assert in_log == [], f"secrets in the server log: {in_log}"
    # Every error above was answered; none escaped as a 500.
    assert "Traceback" not in printed, "a traceback in the server log"
