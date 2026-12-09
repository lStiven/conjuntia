"""Seeding through the API, shared by every e2e test. Each helper creates unique data (emails,
NITs, documents), so no test depends on another's rows.

Accounts are opened the way the product opens them: the platform invites the address, the
link's token is computed with `INVITATION_SECRET` from the invitation's id (the simulated email
lives in the server's memory and cannot be read from outside), and the person activates it.
"""

from __future__ import annotations

import random
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from httpx2 import Client, Response

from mi_conjunto.identity.adapters.invitation_tokens import InvitationTokens
from mi_conjunto.identity.domain.invitation import InvitationId

PASSWORD = "correct horse battery staple"
BOGOTA = ZoneInfo("America/Bogota")
_random = random.SystemRandom()


def unique_email(prefix: str = "e2e") -> str:
    return f"{prefix}-{uuid4().hex[:12]}@example.com"


def unique_document() -> str:
    return str(_random.randrange(10_000_000, 1_999_999_999))


def unique_nit() -> str:
    """A NIT with a valid DIAN check digit and a random body, so communities never collide."""
    body = f"{_random.randrange(800_000_000, 999_999_999)}"
    weights = (3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71)
    total = sum(int(digit) * weight for digit, weight in zip(reversed(body), weights, strict=False))
    remainder = total % 11
    check = remainder if remainder in (0, 1) else 11 - remainder
    return f"{body}-{check}"


def bogota_day(ahead: int = 0) -> str:
    """A day in Colombia, as the gatehouse counts them (ISO date)."""
    today: date = datetime.now(BOGOTA).date()
    return (today + timedelta(days=ahead)).isoformat()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login(api: Client, email: str, password: str = PASSWORD) -> Response:
    return api.post("/identity/token", json={"email": email, "password": password})


def session_headers(api: Client, email: str) -> dict[str, str]:
    answer = login(api, email)
    assert answer.status_code == 200, answer.text
    return bearer(answer.json()["access_token"])


REFRESH_COOKIE = "mc_refresh"
CSRF = {"X-Requested-With": "mi-conjunto"}


def refresh_cookie(response: Response) -> str:
    """The refresh token a login or refresh set. httpx keeps a `Secure` cookie but never sends it
    over `http://`, so the tests carry it by hand."""
    token = response.cookies.get(REFRESH_COOKIE)
    assert token, f"no {REFRESH_COOKIE} cookie in the answer"
    return token


def refresh(api: Client, token: str, origin: str, *, csrf: bool = True) -> Response:
    headers = {"Cookie": f"{REFRESH_COOKIE}={token}", "Origin": origin, **(CSRF if csrf else {})}
    return api.post("/identity/refresh", headers=headers)


def logout(api: Client, token: str, origin: str) -> Response:
    headers = {"Cookie": f"{REFRESH_COOKIE}={token}", "Origin": origin, **CSRF}
    return api.post("/identity/logout", headers=headers)


def expect(response: Response, status: int) -> Response:
    """Assert the status and show the body when it is not the expected one."""
    assert response.status_code == status, f"{response.status_code}: {response.text}"
    return response


@dataclass(frozen=True, slots=True)
class Platform:
    email: str
    headers: dict[str, str]


@dataclass(frozen=True, slots=True)
class Resident:
    person_id: UUID
    email: str
    headers: dict[str, str]


@dataclass(frozen=True, slots=True)
class Community:
    id: UUID
    admin: Resident  # a community administrator, not a platform one
    units: list[UUID]
    owners: dict[UUID, Resident] = field(default_factory=dict)  # unit -> its owner

    @property
    def base(self) -> str:
        return f"/communities/{self.id}"


def invite_and_activate(
    api: Client, invitation_secret: str, platform: Platform, full_name: str
) -> str:
    """An account opened through the platform's invitation; returns its email."""
    email = unique_email("person")
    invited = expect(
        api.post(
            "/identity/invitations",
            headers=platform.headers,
            json={"email": email, "full_name": full_name},
        ),
        201,
    )
    token = InvitationTokens.from_secret(invitation_secret).issue(
        InvitationId(UUID(invited.json()["id"]))
    )
    expect(
        api.post("/identity/invitations/activate", json={"token": token, "password": PASSWORD}),
        201,
    )
    return email


def person_data(email: str | None, full_name: str = "Residente E2E") -> dict[str, object]:
    return {
        "full_name": full_name,
        "document_type": "CC",
        "document_number": unique_document(),
        "email": email,
    }


def register_owner(
    api: Client, invitation_secret: str, platform: Platform, community: Community, unit: UUID
) -> Resident:
    """An owner with an account: staff register the address that already has one, so the
    person is linked at once."""
    email = invite_and_activate(api, invitation_secret, platform, "Propietaria E2E")
    registered = expect(
        api.post(
            f"{community.base}/units/{unit}/owners",
            headers=community.admin.headers,
            json={"person": person_data(email, "Propietaria E2E")},
        ),
        201,
    )
    return Resident(
        person_id=UUID(registered.json()["person_id"]),
        email=email,
        headers=session_headers(api, email),
    )


def register_guard(
    api: Client, invitation_secret: str, platform: Platform, community: Community
) -> Resident:
    """A guard who lives elsewhere: registered as staff (no unit) and given the `guard` role."""
    email = invite_and_activate(api, invitation_secret, platform, "Vigilante E2E")
    registered = expect(
        api.post(
            f"{community.base}/staff",
            headers=community.admin.headers,
            json={**person_data(email, "Vigilante E2E")},
        ),
        201,
    )
    person_id = registered.json()["person_id"]
    roles = expect(api.get(f"{community.base}/roles", headers=community.admin.headers), 200)
    guard_role = next(role["id"] for role in roles.json() if role["name"] == "guard")
    expect(
        api.post(
            f"{community.base}/role-assignments",
            headers=community.admin.headers,
            json={"person_id": person_id, "role_id": guard_role},
        ),
        201,
    )
    return Resident(person_id=UUID(person_id), email=email, headers=session_headers(api, email))


def units_csv(rows: list[tuple[str, str, str]]) -> bytes:
    body = "\n".join(",".join(row) for row in rows)
    return f"tower,number,coefficient\n{body}\n".encode()


def build_community(
    api: Client, invitation_secret: str, platform: Platform, *, units: int, owners: int
) -> Community:
    created = expect(
        api.post(
            "/communities",
            headers=platform.headers,
            json={
                "name": "Torres E2E",
                "nit": unique_nit(),
                "city": "Bogotá",
                "address": "Calle 1 # 2-3",
            },
        ),
        201,
    )
    community_id = UUID(created.json()["id"])
    # The first administrator needs an account already: the platform invites it first.
    admin_email = invite_and_activate(api, invitation_secret, platform, "Administradora E2E")
    appointed = expect(
        api.post(
            f"/communities/{community_id}/administrators",
            headers=platform.headers,
            json={
                "full_name": "Administradora E2E",
                "document_type": "CC",
                "document_number": unique_document(),
                "email": admin_email,
            },
        ),
        201,
    )
    admin = Resident(
        person_id=UUID(appointed.json()["person_id"]),
        email=admin_email,
        headers=session_headers(api, admin_email),
    )
    # Coefficients that add up to 90 %, under the 100 % ceiling; exact six-decimal strings.
    share = f"{90 / units:.6f}"
    expect(
        api.post(
            f"/communities/{community_id}/units",
            headers={**admin.headers, "Content-Type": "text/csv"},
            content=units_csv([("A", str(100 + n), share) for n in range(units)]),
        ),
        201,
    )
    listed = expect(api.get(f"/communities/{community_id}/units", headers=admin.headers), 200)
    unit_ids = [UUID(unit["id"]) for unit in listed.json()]
    built = Community(id=community_id, admin=admin, units=unit_ids)
    for unit in unit_ids[:owners]:
        built.owners[unit] = register_owner(api, invitation_secret, platform, built, unit)
    return built


def fire_together(
    base_url: str, calls: list[Callable[[Client], Response]], timeout: float = 60
) -> list[Response]:
    """Send every call at the same instant, each from its own client and thread, released by a
    barrier once all are connected, so the server really receives them together."""
    barrier = threading.Barrier(len(calls))

    def one(call: Callable[[Client], Response]) -> Response:
        with Client(base_url=base_url, timeout=timeout) as client:
            client.get("/health")  # open the connection before the barrier
            barrier.wait(timeout=timeout)
            return call(client)

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(one, calls))


def statuses(responses: list[Response]) -> list[int]:
    return sorted(response.status_code for response in responses)


def run_jobs(api: Client, job_runner_secret: str) -> dict[str, int]:
    """What the external cron does every minute: run the due jobs."""
    answer = expect(api.post("/internal/jobs/run", headers=bearer(job_runner_secret)), 200)
    counts: dict[str, int] = answer.json()
    return counts
