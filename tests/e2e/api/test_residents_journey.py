"""Phase 2, J8-J9: a unit's people over a whole lease (tenant, household, extension, not renewing,
a successor moved and cancelled) and roles whose permission changes on the very next request.

History is read back as the owner role: nothing is deleted, every ending is a `valid_until`.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from httpx2 import Client, Response
from sqlalchemy import text
from tests.e2e.conftest import Server
from tests.e2e.helpers import Community, Resident, bogota_day, expect, person_data, unique_email

Builder = Callable[..., Community]


def _post(api: Client, who: Resident, url: str, body: dict[str, Any] | None = None) -> Response:
    return api.post(url, headers=who.headers, json=body or {})


def _tenant(start: int, end: int) -> dict[str, Any]:
    """A tenant whose address has no account yet: the registration invites it."""
    return {
        "person": person_data(unique_email("tenant"), "Inquilina E2E"),
        "start": bogota_day(start),
        "end": bogota_day(end),
    }


def _minor(name: str, sponsor: str) -> dict[str, Any]:
    return {"person": {"full_name": name, "is_minor": True}, "sponsor_person_id": sponsor}


def _history(server: Server, unit: UUID) -> list[Any]:
    with server.owner_engine.connect() as connection:
        return list(
            connection.execute(
                text(
                    "SELECT id, kind, valid_from, valid_until FROM residents.person_unit "
                    "WHERE unit_id = :u ORDER BY valid_from, kind"
                ),
                {"u": unit},
            )
        )


def test_j8_a_lease_from_registration_to_successor_keeps_every_rule_and_all_history(
    api: Client, server: Server, community: Builder
) -> None:
    built = community(units=1, owners=1)
    unit = built.units[0]
    owner, admin = built.owners[unit], built.admin
    url = f"{built.base}/units/{unit}"

    leased = expect(_post(api, owner, f"{url}/tenants", _tenant(0, 30)), 201).json()
    tenancy, tenant = leased["relation"]["id"], leased["person_id"]
    household = [
        expect(_post(api, admin, f"{url}/household", _minor(f"Menor {n}", tenant)), 201)
        for n in range(4)
    ]
    fifth = _post(api, admin, f"{url}/household", _minor("Menor 5", tenant))
    extended = expect(
        _post(api, owner, f"{url}/relations/{tenancy}/lease-end", {"end": bogota_day(60)}), 200
    )
    marked = expect(_post(api, owner, f"{url}/relations/{tenancy}/not-renewing"), 200)
    late = _post(api, owner, f"{url}/relations/{tenancy}/lease-end", {"end": bogota_day(80)})
    successor = expect(_post(api, owner, f"{url}/tenants", _tenant(61, 400)), 201).json()
    moved = expect(
        _post(
            api,
            owner,
            f"{url}/relations/{successor['relation']['id']}/lease-dates",
            {"start": bogota_day(70)},
        ),
        200,
    )
    cancelled = expect(
        # Only units.manage closes a tenancy (a known limit, residents/CLAUDE.md).
        _post(api, admin, f"{url}/relations/{successor['relation']['id']}/close"),
        200,
    )
    leaving = household[0].json()["relation"]["id"]
    removed = expect(_post(api, admin, f"{url}/relations/{leaving}/close"), 200)
    listed = expect(api.get(f"{url}/relations", headers=admin.headers), 200).json()

    assert fifth.status_code == 409, fifth.text  # at most 4 household per unit
    # The household follows the tenant: the extension moved all five ends together.
    ends = {relation["valid_until"] for relation in extended.json()}
    assert len(extended.json()) == 5 and len(ends) == 1
    assert next(iter(ends)).startswith(f"{bogota_day(61)}T05:00:00")
    assert marked.json()["not_renewing"] is True
    assert late.status_code == 422, late.text  # a lease marked not renewing is never extended
    assert moved.json()[0]["valid_from"].startswith(f"{bogota_day(70)}T05:00:00")
    # Cancelled before it started: an empty range, never deleted.
    assert cancelled.json()[0]["valid_until"] == cancelled.json()[0]["valid_from"]
    assert removed.json()[0]["valid_until"] is not None
    active = sorted(r["kind"] for r in listed if r["valid_until"] is None)
    assert active == ["owner"]  # every other relation here has an end (the lease, or a closing)
    in_force = [r for r in listed if r["id"] != leaving and r["kind"] == "household"]
    assert len(in_force) == 3
    history = _history(server, unit)
    assert sorted(row.kind for row in history) == ["household"] * 4 + ["owner"] + ["tenant"] * 2
    assert all(row.valid_until is not None for row in history if row.kind != "owner")


def test_j8_a_unit_takes_at_most_the_rules_number_of_tenants_at_once(
    api: Client, community: Builder
) -> None:
    built = community(units=1, owners=1)
    unit = built.units[0]
    owner = built.owners[unit]
    url = f"{built.base}/units/{unit}/tenants"

    first = _post(api, owner, url, _tenant(0, 90))
    second = _post(api, owner, url, _tenant(0, 90))
    third = _post(api, owner, url, _tenant(0, 90))  # the default max_tenants_per_unit is 2

    assert (first.status_code, second.status_code, third.status_code) == (201, 201, 409)


def test_j9_a_role_grants_its_permission_on_the_next_request_and_loses_it_when_ended(
    api: Client, server: Server, community: Builder
) -> None:
    built = community(units=1, owners=1)
    owner, admin = built.owners[built.units[0]], built.admin
    roles_url = f"{built.base}/roles"

    before = api.get(roles_url, headers=owner.headers)
    role = expect(
        _post(
            api,
            admin,
            roles_url,
            {"name": "configuradora", "permissions": ["community.configure"]},
        ),
        201,
    ).json()
    assignment = expect(
        _post(
            api,
            admin,
            f"{built.base}/role-assignments",
            {"person_id": str(owner.person_id), "role_id": role["id"]},
        ),
        201,
    ).json()
    granted = api.get(roles_url, headers=owner.headers)
    ended = expect(_post(api, admin, f"{built.base}/role-assignments/{assignment['id']}/end"), 200)
    after = api.get(roles_url, headers=owner.headers)

    assert before.status_code == 403  # a member without the permission
    assert granted.status_code == 200  # same token: permissions are read on every request
    assert after.status_code == 403
    assert ended.json()["valid_until"] is not None
    with server.owner_engine.connect() as connection:
        kept = connection.execute(
            text("SELECT valid_until FROM residents.role_assignment WHERE id = :a"),
            {"a": assignment["id"]},
        ).scalar_one()
    assert kept is not None  # ended, not deleted
    # A role that ended now: the database stored the same instant the API answered.
    assert abs(kept - datetime.fromisoformat(ended.json()["valid_until"])) < timedelta(seconds=1)
