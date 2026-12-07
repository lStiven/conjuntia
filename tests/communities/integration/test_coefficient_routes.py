"""Coefficient updates over HTTP: PATCH .../units (CSV) and PATCH .../units/{unit_id}."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.tables import CoefficientChangeRow
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context

from .test_units_routes import CSV, HEADER, community, load

STARTING = HEADER + "A,1,40\nA,2,30\nB,1,20\n"


@pytest.fixture
def admin_id(open_account: Callable[..., AccountId]) -> AccountId:
    return open_account(administrator=True)


@pytest.fixture
def admin(admin_id: AccountId, auth_headers: Callable[..., dict[str, str]]) -> dict[str, str]:
    return auth_headers()


@pytest.fixture
def loaded(client: TestClient, admin: dict[str, str]) -> UUID:
    a = community(client, admin, "900123456-8")
    assert load(client, admin, a, STARTING)[0] == 201
    return a


def patch_csv(
    client: TestClient, headers: dict[str, str], community_id: UUID, body: str
) -> tuple[int, Any]:
    response = client.patch(
        f"/communities/{community_id}/units", content=body, headers={**headers, **CSV}
    )
    return response.status_code, response.json()


def patch_one(
    client: TestClient, headers: dict[str, str], community_id: UUID, unit_id: object, body: object
) -> tuple[int, Any]:
    response = client.patch(
        f"/communities/{community_id}/units/{unit_id}", json=body, headers=headers
    )
    return response.status_code, response.json()


def units(client: TestClient, admin: dict[str, str], community_id: UUID) -> dict[str, Any]:
    listed = client.get(f"/communities/{community_id}/units", headers=admin).json()
    return {f"{u['tower']}{u['number']}": u for u in listed}


def coefficients(client: TestClient, admin: dict[str, str], community_id: UUID) -> dict[str, str]:
    return {key: u["coefficient"] for key, u in units(client, admin, community_id).items()}


def audit(
    session_factory: sessionmaker[Session], community_id: UUID
) -> list[tuple[UUID, Decimal, Decimal, UUID]]:
    with session_factory() as session:
        set_community_context(session, community_id)
        rows = session.execute(
            select(
                CoefficientChangeRow.unit_id,
                CoefficientChangeRow.previous_coefficient,
                CoefficientChangeRow.new_coefficient,
                CoefficientChangeRow.changed_by,
            ).order_by(CoefficientChangeRow.new_coefficient)
        )
        return [(r.unit_id, r.previous_coefficient, r.new_coefficient, r.changed_by) for r in rows]


# CSV


def test_csv_updates_listed_units_reports_unchanged_and_audits(
    client: TestClient,
    admin: dict[str, str],
    admin_id: AccountId,
    loaded: UUID,
    session_factory: sessionmaker[Session],
) -> None:
    status, body = patch_csv(client, admin, loaded, HEADER + "A,1,45\nA,2,30.000\nB,1,25\n")

    assert status == 200
    assert body == {
        "units_updated": 2,
        "unchanged": [{"line": 3, "tower": "A", "number": "2"}],
        "total_coefficient": "100.000000",
    }
    assert coefficients(client, admin, loaded) == {
        "A1": "45.000000",
        "A2": "30.000000",
        "B1": "25.000000",
    }
    by_key = units(client, admin, loaded)
    assert audit(session_factory, loaded) == [
        (UUID(by_key["B1"]["id"]), Decimal(20), Decimal(25), admin_id),
        (UUID(by_key["A1"]["id"]), Decimal(40), Decimal(45), admin_id),
    ]


def test_csv_with_unknown_units_is_422_with_lines_and_changes_nothing(
    client: TestClient, admin: dict[str, str], loaded: UUID, session_factory: sessionmaker[Session]
) -> None:
    status, body = patch_csv(client, admin, loaded, HEADER + "A,1,41\nZ,9,1\n")

    assert status == 422
    assert body["detail"] == {
        "message": "Some rows name units that do not exist",
        "errors": [{"line": 3, "message": "No unit of the community has this tower and number"}],
        "truncated": False,
    }
    assert coefficients(client, admin, loaded)["A1"] == "40.000000"
    assert audit(session_factory, loaded) == []


def test_csv_above_100_is_409_with_the_total_and_changes_nothing(
    client: TestClient, admin: dict[str, str], loaded: UUID, session_factory: sessionmaker[Session]
) -> None:
    status, body = patch_csv(client, admin, loaded, HEADER + "A,1,50.050001\n")

    assert status == 409
    assert body["detail"]["total_coefficient"] == "100.050001"
    assert coefficients(client, admin, loaded)["A1"] == "40.000000"
    assert audit(session_factory, loaded) == []


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (HEADER + "A,1,0,5\n", 422),
        (HEADER + "A,1,0\n", 422),
        ("tower,number\nA,1\n", 422),
        (HEADER, 422),
        (HEADER + "A,1,10\nA,1,11\n", 409),
    ],
)
def test_malformed_csv_is_rejected_and_changes_nothing(
    client: TestClient,
    admin: dict[str, str],
    loaded: UUID,
    session_factory: sessionmaker[Session],
    body: str,
    expected: int,
) -> None:
    status, answer = patch_csv(client, admin, loaded, body)
    assert status == expected
    assert set(answer["detail"]) == {"message", "errors", "truncated"}
    assert coefficients(client, admin, loaded)["A1"] == "40.000000"
    assert audit(session_factory, loaded) == []


def test_csv_needs_text_csv_and_an_existing_community(
    client: TestClient, admin: dict[str, str], loaded: UUID
) -> None:
    json_body = client.patch(f"/communities/{loaded}/units", json=[], headers=admin)
    assert json_body.status_code == 415
    assert patch_csv(client, admin, uuid4(), HEADER + "A,1,1\n")[0] == 404


def test_csv_in_another_charset_is_415_and_changes_nothing(
    client: TestClient,
    admin: dict[str, str],
    loaded: UUID,
    session_factory: sessionmaker[Session],
) -> None:
    response = client.patch(
        f"/communities/{loaded}/units",
        content=(HEADER + "A,1,30\n").encode("cp1252"),
        headers={**admin, "Content-Type": "text/csv; charset=windows-1252"},
    )
    assert response.status_code == 415
    assert response.json() == {"detail": "Send text/csv in UTF-8"}
    assert coefficients(client, admin, loaded)["A1"] == "40.000000"
    assert audit(session_factory, loaded) == []


def test_csv_only_reaches_units_of_its_own_community(
    client: TestClient, admin: dict[str, str], loaded: UUID
) -> None:
    b = community(client, admin, "800197268-4")
    assert load(client, admin, b, HEADER + "Z,9,10\n")[0] == 201
    # A has no unit Z9, even though B does.
    assert patch_csv(client, admin, loaded, HEADER + "Z,9,11\n")[0] == 422
    assert coefficients(client, admin, b) == {"Z9": "10.000000"}


# One unit (the community starts at A1 40 + A2 30 + B1 20 = 90)


def test_one_unit_is_updated_audited_and_answered(
    client: TestClient,
    admin: dict[str, str],
    admin_id: AccountId,
    loaded: UUID,
    session_factory: sessionmaker[Session],
) -> None:
    a1 = units(client, admin, loaded)["A1"]

    status, body = patch_one(client, admin, loaded, a1["id"], {"coefficient": "30.5"})

    assert status == 200
    assert body == {
        "unit": {**a1, "coefficient": "30.500000"},
        "changed": True,
        "total_coefficient": "80.500000",
    }
    assert units(client, admin, loaded)["A1"] == body["unit"]
    assert audit(session_factory, loaded) == [
        (UUID(a1["id"]), Decimal(40), Decimal("30.5"), admin_id)
    ]


def test_the_same_coefficient_is_unchanged_and_not_audited(
    client: TestClient, admin: dict[str, str], loaded: UUID, session_factory: sessionmaker[Session]
) -> None:
    a1 = units(client, admin, loaded)["A1"]

    status, body = patch_one(client, admin, loaded, a1["id"], {"coefficient": "40.0"})

    assert (status, body) == (
        200,
        {"unit": a1, "changed": False, "total_coefficient": "90.000000"},
    )
    assert audit(session_factory, loaded) == []


def test_one_unit_above_100_is_409_and_changes_nothing(
    client: TestClient, admin: dict[str, str], loaded: UUID, session_factory: sessionmaker[Session]
) -> None:
    a1 = units(client, admin, loaded)["A1"]

    status, body = patch_one(client, admin, loaded, a1["id"], {"coefficient": "50.050001"})

    assert status == 409
    assert body["detail"]["total_coefficient"] == "100.050001"
    assert "above 100.05" in body["detail"]["message"]
    assert units(client, admin, loaded)["A1"] == a1
    assert audit(session_factory, loaded) == []


def test_one_unit_may_reach_100_plus_the_tolerance_and_a_zero_tolerance_forbids_it(
    client: TestClient, admin: dict[str, str], loaded: UUID
) -> None:
    a1 = units(client, admin, loaded)["A1"]
    status, body = patch_one(client, admin, loaded, a1["id"], {"coefficient": "50.05"})
    assert (status, body["total_coefficient"]) == (200, "100.050000")

    zero = client.patch(
        f"/communities/{loaded}/rules", json={"coefficient_tolerance": "0"}, headers=admin
    )
    assert zero.status_code == 409  # the total already exceeds 100: lowering is refused
    assert patch_one(client, admin, loaded, a1["id"], {"coefficient": "50.01"})[0] == 200
    assert (
        client.patch(
            f"/communities/{loaded}/rules", json={"coefficient_tolerance": "0"}, headers=admin
        ).status_code
        == 409
    )
    assert patch_one(client, admin, loaded, a1["id"], {"coefficient": "50"})[0] == 200
    zero_now = client.patch(
        f"/communities/{loaded}/rules", json={"coefficient_tolerance": "0"}, headers=admin
    )
    assert zero_now.status_code == 200
    status, body = patch_one(client, admin, loaded, a1["id"], {"coefficient": "50.000001"})
    assert status == 409
    assert body["detail"]["message"].endswith("above 100")


@pytest.mark.parametrize(
    "body",
    [
        {"coefficient": 30.5},  # a JSON number: coefficients travel as strings, never floats
        {"coefficient": "0,5"},
        {"coefficient": "0"},
        {"coefficient": "100.000001"},
        {"coefficient": "1.1234567"},
        {"coefficient": "x"},
        {"coefficient": "1" * 21},
        {},
    ],
)
def test_an_invalid_coefficient_is_422(
    client: TestClient, admin: dict[str, str], loaded: UUID, body: object
) -> None:
    a1 = units(client, admin, loaded)["A1"]
    assert patch_one(client, admin, loaded, a1["id"], body)[0] == 422
    assert units(client, admin, loaded)["A1"] == a1


def test_a_unit_of_another_community_looks_exactly_like_a_missing_one(
    client: TestClient, admin: dict[str, str], loaded: UUID
) -> None:
    b = community(client, admin, "800197268-4")
    foreign = units(client, admin, loaded)["A1"]
    change = {"coefficient": "1"}

    via_b = patch_one(client, admin, b, foreign["id"], change)
    missing = patch_one(client, admin, b, uuid4(), change)

    assert via_b == missing == (404, {"detail": "Unit not found"})
    assert units(client, admin, loaded)["A1"] == foreign
    assert patch_one(client, admin, uuid4(), uuid4(), change) == (
        404,
        {"detail": "Community not found"},
    )


def test_accounts_outside_the_community_get_404_and_anonymous_401(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    admin: dict[str, str],
    loaded: UUID,
) -> None:
    a1 = units(client, admin, loaded)["A1"]
    open_account("bob@example.com")
    bob = auth_headers("bob@example.com")
    for headers, expected in ((bob, 404), ({}, 401)):
        assert patch_csv(client, headers, loaded, HEADER + "A,1,1\n")[0] == expected
        assert patch_one(client, headers, loaded, a1["id"], {"coefficient": "1"})[0] == expected
    assert units(client, admin, loaded)["A1"] == a1
