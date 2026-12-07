"""Units endpoints: platform-administrator only, all-or-nothing load, community scoping."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mi_conjunto.identity.domain.account import AccountId

CSV = {"Content-Type": "text/csv"}
HEADER = "tower,number,coefficient\n"
GOOD = HEADER + "A,101,33.333334\nA,102,33.333333\nB,201,33.333333\n"


def community(client: TestClient, headers: dict[str, str], nit: str) -> UUID:
    body = {"name": "Torres", "nit": nit, "city": "Bogotá", "address": "Calle 1"}
    response = client.post("/communities", json=body, headers=headers)
    assert response.status_code == 201
    return UUID(response.json()["id"])


@pytest.fixture
def admin(
    open_account: Callable[..., AccountId], auth_headers: Callable[..., dict[str, str]]
) -> dict[str, str]:
    open_account(administrator=True)
    return auth_headers()


def load(
    client: TestClient,
    headers: dict[str, str],
    community_id: UUID,
    body: str | bytes | Iterator[bytes],
) -> tuple[int, dict[str, object]]:
    response = client.post(
        f"/communities/{community_id}/units", content=body, headers={**headers, **CSV}
    )
    return response.status_code, response.json()


def test_load_then_list_ordered_and_get(client: TestClient, admin: dict[str, str]) -> None:
    a = community(client, admin, "900123456-8")
    status, body = load(client, admin, a, GOOD)
    assert (status, body) == (
        201,
        {"units_created": 3, "skipped": [], "total_coefficient": "100.000000"},
    )

    listed = client.get(f"/communities/{a}/units", headers=admin).json()
    assert [(u["tower"], u["number"]) for u in listed] == [("A", "101"), ("A", "102"), ("B", "201")]
    assert listed[0]["coefficient"] == "33.333334"
    one = client.get(f"/communities/{a}/units/{listed[1]['id']}", headers=admin)
    assert one.status_code == 200
    assert one.json() == listed[1]


@pytest.mark.parametrize(
    "content_type",
    [
        "text/csv; charset=utf-8",
        "text/csv;charset=UTF-8",
        'text/csv; charset="utf-8"',
        "TEXT/CSV; Charset=Utf-8",
        "text/csv; header=present",
    ],
)
def test_utf8_or_no_charset_is_accepted(
    client: TestClient, admin: dict[str, str], content_type: str
) -> None:
    a = community(client, admin, "900123456-8")
    response = client.post(
        f"/communities/{a}/units", content=GOOD, headers={**admin, "Content-Type": content_type}
    )
    assert response.status_code == 201


@pytest.mark.parametrize(
    "content_type",
    [
        "text/csv; charset=windows-1252",
        "text/csv; charset=ISO-8859-1",
        "text/csv; charset=utf-16",
        "text/csv; charset=",
        "text/csv; charset=utf-8; charset=windows-1252",
        "text/csv; header=present; charset=windows-1252",
    ],
)
def test_another_charset_is_415_and_leaves_no_unit(
    client: TestClient, admin: dict[str, str], content_type: str
) -> None:
    """Excel on Windows exports CSV as windows-1252: rejected up front, not read as UTF-8."""
    a = community(client, admin, "900123456-8")
    response = client.post(
        f"/communities/{a}/units",
        content=GOOD.encode("cp1252"),
        headers={**admin, "Content-Type": content_type},
    )
    assert response.status_code == 415
    assert response.json() == {"detail": "Send text/csv in UTF-8"}
    assert client.get(f"/communities/{a}/units", headers=admin).json() == []


def test_a_quoted_cell_with_a_line_break_is_rejected_not_altered(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    status, body = load(client, admin, a, HEADER + '"A\nB",1,100\n')
    assert status == 422
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert detail["errors"] == [{"line": 2, "message": "A cell must not contain a line break"}]
    assert client.get(f"/communities/{a}/units", headers=admin).json() == []


def test_header_errors_share_the_422_body_shape(client: TestClient, admin: dict[str, str]) -> None:
    a = community(client, admin, "900123456-8")
    for body in ("", "tower,number\nA,1\n"):
        status, parsed = load(client, admin, a, body)
        assert status == 422
        detail = parsed["detail"]
        assert isinstance(detail, dict)
        assert set(detail) == {"message", "errors", "truncated"}
        assert detail["errors"] == [] and detail["truncated"] is False


def test_reloading_the_same_file_is_200_with_every_row_skipped(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    assert load(client, admin, a, GOOD)[0] == 201
    before = client.get(f"/communities/{a}/units", headers=admin).json()
    status, body = load(client, admin, a, GOOD)
    assert status == 200
    assert body["units_created"] == 0
    assert body["skipped"] == [
        {"line": 2, "tower": "A", "number": "101", "reason": "Already exists"},
        {"line": 3, "tower": "A", "number": "102", "reason": "Already exists"},
        {"line": 4, "tower": "B", "number": "201", "reason": "Already exists"},
    ]
    assert client.get(f"/communities/{a}/units", headers=admin).json() == before


def test_a_later_load_adds_new_units_and_reports_a_changed_coefficient(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    assert load(client, admin, a, HEADER + "A,1,40\nA,2,30\n")[0] == 201
    status, body = load(client, admin, a, HEADER + "A,2,25\nB,1,20.5\n")
    assert status == 201
    assert body == {
        "units_created": 1,
        "skipped": [
            {
                "line": 2,
                "tower": "A",
                "number": "2",
                "reason": "Already exists with coefficient 30; the file has 25",
            }
        ],
        "total_coefficient": "90.500000",
    }
    listed = client.get(f"/communities/{a}/units", headers=admin).json()
    assert [(u["tower"], u["number"], u["coefficient"]) for u in listed] == [
        ("A", "1", "40.000000"),
        ("A", "2", "30.000000"),
        ("B", "1", "20.500000"),
    ]


def test_duplicates_in_the_file_win_over_a_total_above_100(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    status, body = load(client, admin, a, HEADER + "A,1,60\nA,1,60\n")
    assert status == 409
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert [e["line"] for e in detail["errors"]] == [3]


def test_get_community(client: TestClient, admin: dict[str, str]) -> None:
    a = community(client, admin, "900123456-8")
    response = client.get(f"/communities/{a}", headers=admin)
    assert response.status_code == 200
    assert response.json()["nit"] == "900123456-8"
    assert client.get(f"/communities/{uuid4()}", headers=admin).status_code == 404


def test_the_total_has_six_decimals_whatever_the_file_wrote(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    status, body = load(client, admin, a, HEADER + "A,1,50\nA,2,30.0000000000\n")
    assert (status, body["total_coefficient"]) == (201, "80.000000")
    status, body = load(client, admin, a, HEADER + "A,1,50\n")
    assert (status, body["total_coefficient"]) == (200, "80.000000")
    status, body = load(client, admin, a, HEADER + "B,1,30\n")
    assert status == 409
    assert body["detail"] == {
        "message": "The community's coefficients would add up to 110, above 100.05",
        "total_coefficient": "110.000000",
    }


def test_a_total_below_100_is_accepted(client: TestClient, admin: dict[str, str]) -> None:
    a = community(client, admin, "900123456-8")
    status, body = load(client, admin, a, HEADER + "A,1,50\nA,2,49.999999\n")
    assert status == 201
    assert body["total_coefficient"] == "99.999999"


def test_a_load_above_100_plus_the_tolerance_is_409_with_the_total_and_leaves_no_unit(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    status, body = load(client, admin, a, HEADER + "A,1,50\nA,2,50.050001\n")
    assert status == 409
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert detail["total_coefficient"] == "100.050001"
    assert "100.050001" in detail["message"] and "above 100.05" in detail["message"]
    assert client.get(f"/communities/{a}/units", headers=admin).json() == []


def test_a_load_may_reach_100_plus_the_default_tolerance(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    status, body = load(client, admin, a, HEADER + "A,1,50\nA,2,50.05\n")
    assert (status, body["total_coefficient"]) == (201, "100.050000")


def patch_rules(
    client: TestClient, headers: dict[str, str], community_id: UUID, body: dict[str, object]
) -> int:
    return client.patch(
        f"/communities/{community_id}/rules", json=body, headers=headers
    ).status_code


def test_the_community_tolerance_moves_the_cap_of_its_loads_only(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    b = community(client, admin, "800197268-4")
    assert patch_rules(client, admin, a, {"coefficient_tolerance": "0"}) == 200
    assert patch_rules(client, admin, b, {"coefficient_tolerance": "1"}) == 200
    over = HEADER + "A,1,50\nA,2,50.5\n"
    status, body = load(client, admin, a, over)
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert (status, detail["message"]) == (
        409,
        "The community's coefficients would add up to 100.5, above 100",
    )
    assert load(client, admin, b, over)[0] == 201


def test_invalid_rows_are_422_with_lines_and_leave_nothing(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    status, body = load(client, admin, a, HEADER + 'A,1,50\nA,2,"0,5"\nA,3,0.1234567\n')
    assert status == 422
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert [e["line"] for e in detail["errors"]] == [3, 4]
    assert "0,5" not in str(detail) and "0.1234567" not in str(detail)
    assert client.get(f"/communities/{a}/units", headers=admin).json() == []


@pytest.mark.parametrize("body", ["", "tower,number\nA,1\n", HEADER, b"\xff\xfe"])
def test_bad_file_is_422(client: TestClient, admin: dict[str, str], body: str | bytes) -> None:
    a = community(client, admin, "900123456-8")
    assert load(client, admin, a, body)[0] == 422


def test_duplicate_rows_are_409_and_leave_nothing(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    status, body = load(client, admin, a, HEADER + "A,1,50\nA,1,50\n")
    assert status == 409
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert [e["line"] for e in detail["errors"]] == [3]
    assert client.get(f"/communities/{a}/units", headers=admin).json() == []


def test_new_rows_above_the_existing_total_are_409_and_keep_the_first_load(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    assert load(client, admin, a, GOOD)[0] == 201
    status, body = load(client, admin, a, HEADER + "A,101,1\nZ,9,0.050001\n")
    assert status == 409
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert detail["total_coefficient"] == "100.050001"
    assert len(client.get(f"/communities/{a}/units", headers=admin).json()) == 3


def test_the_same_tower_and_number_may_exist_in_two_communities(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    b = community(client, admin, "800197268-4")
    assert load(client, admin, a, GOOD)[0] == 201
    status, body = load(client, admin, b, GOOD)
    # A's units neither skip B's rows nor count towards B's total.
    assert (status, body["units_created"], body["skipped"]) == (201, 3, [])
    assert body["total_coefficient"] == "100.000000"


def test_content_type_must_be_csv(client: TestClient, admin: dict[str, str]) -> None:
    a = community(client, admin, "900123456-8")
    for content_type in ("application/json", "multipart/form-data"):
        response = client.post(
            f"/communities/{a}/units", content=GOOD, headers={**admin, "Content-Type": content_type}
        )
        assert response.status_code == 415
    assert client.post(f"/communities/{a}/units", content=GOOD, headers=admin).status_code == 415


def test_unknown_community_is_404_everywhere(client: TestClient, admin: dict[str, str]) -> None:
    missing = uuid4()
    assert load(client, admin, missing, GOOD)[0] == 404
    assert client.get(f"/communities/{missing}/units", headers=admin).status_code == 404
    assert client.get(f"/communities/{missing}/units/{uuid4()}", headers=admin).status_code == 404


def test_a_unit_of_another_community_looks_exactly_like_a_missing_one(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    b = community(client, admin, "800197268-4")
    load(client, admin, a, GOOD)
    foreign = client.get(f"/communities/{a}/units", headers=admin).json()[0]["id"]

    via_b = client.get(f"/communities/{b}/units/{foreign}", headers=admin)
    nonexistent = client.get(f"/communities/{b}/units/{uuid4()}", headers=admin)
    assert via_b.status_code == nonexistent.status_code == 404
    assert via_b.json() == nonexistent.json()
    assert client.get(f"/communities/{b}/units", headers=admin).json() == []


def test_malformed_ids_are_422(client: TestClient, admin: dict[str, str]) -> None:
    assert client.get("/communities/nope/units", headers=admin).status_code == 422
    a = community(client, admin, "900123456-8")
    assert client.get(f"/communities/{a}/units/nope", headers=admin).status_code == 422


def test_accounts_outside_the_community_get_404_and_anonymous_401(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    admin: dict[str, str],
) -> None:
    a = community(client, admin, "900123456-8")
    open_account("bob@example.com")
    bob = auth_headers("bob@example.com")
    for headers, expected in ((bob, 404), ({}, 401)):
        assert load(client, headers, a, GOOD)[0] == expected
        assert client.get(f"/communities/{a}", headers=headers).status_code == expected
        assert client.get(f"/communities/{a}/units", headers=headers).status_code == expected
        assert (
            client.get(f"/communities/{a}/units/{uuid4()}", headers=headers).status_code == expected
        )
