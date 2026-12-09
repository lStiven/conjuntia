"""Phase 2, J1-J4: units loaded and changed by CSV through the real server, and what PostgreSQL
keeps afterwards (exact coefficients, nothing half-written, one audit row per real change)."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any
from uuid import UUID

from httpx2 import Client, Response
from sqlalchemy import text
from tests.e2e.conftest import Server
from tests.e2e.helpers import Community, expect, units_csv

Builder = Callable[..., Community]
CSV = {"Content-Type": "text/csv"}


def _load(api: Client, built: Community, rows: list[tuple[str, str, str]]) -> Response:
    return api.post(
        f"{built.base}/units", headers={**built.admin.headers, **CSV}, content=units_csv(rows)
    )


def _stored(server: Server, built: Community) -> dict[str, Decimal]:
    """What the database holds, read as the owner: `tower+number -> coefficient`."""
    with server.owner_engine.connect() as connection:
        rows = connection.execute(
            text("SELECT tower, number, coefficient FROM communities.unit WHERE community_id = :c"),
            {"c": built.id},
        )
        return {f"{row.tower}{row.number}": row.coefficient for row in rows}


def _audit(server: Server, built: Community) -> list[Any]:
    with server.owner_engine.connect() as connection:
        return list(
            connection.execute(
                text(
                    "SELECT u.tower, u.number, c.previous_coefficient, c.new_coefficient, "
                    "c.changed_by FROM communities.coefficient_change c "
                    "JOIN communities.unit u "
                    "ON (u.community_id, u.id) = (c.community_id, c.unit_id) "
                    "WHERE c.community_id = :c ORDER BY c.changed_at"
                ),
                {"c": built.id},
            )
        )


def _account_id(api: Client, headers: dict[str, str]) -> UUID:
    return UUID(expect(api.get("/identity/me", headers=headers), 200).json()["id"])


def test_j1_a_csv_load_adds_units_with_exact_six_decimal_coefficients(
    api: Client, server: Server, community: Builder
) -> None:
    built = community(units=3, owners=0)  # A100..A102 at 30 % each

    loaded = expect(_load(api, built, [("B", "1", "9.5"), ("B", "2", "0.000001")]), 201)
    listed = expect(api.get(f"{built.base}/units", headers=built.admin.headers), 200).json()

    assert loaded.json() == {
        "units_created": 2,
        "skipped": [],
        "total_coefficient": "99.500001",
    }
    assert {f"{u['tower']}{u['number']}": u["coefficient"] for u in listed} == {
        "A100": "30.000000",
        "A101": "30.000000",
        "A102": "30.000000",
        "B1": "9.500000",
        "B2": "0.000001",
    }
    stored = _stored(server, built)
    assert sum(stored.values(), Decimal(0)) == Decimal("99.500001")  # exact, no float rounding


def test_j2_a_rejected_csv_creates_no_unit_at_all(
    api: Client, server: Server, community: Builder
) -> None:
    built = community(units=3, owners=0)
    before = _stored(server, built)

    bad_row = _load(api, built, [("B", "1", "1"), ("B", "2", "0,5")])
    repeated = _load(api, built, [("B", "1", "1"), ("B", "1", "1")])
    above = _load(api, built, [("B", "1", "1"), ("B", "2", "9.050001")])  # 100.050001 in total

    assert bad_row.status_code == 422, bad_row.text
    assert [e["line"] for e in bad_row.json()["detail"]["errors"]] == [3]
    assert repeated.status_code == 409, repeated.text
    assert above.status_code == 409, above.text
    assert above.json()["detail"]["total_coefficient"] == "100.050001"
    assert _stored(server, built) == before  # not even the valid first rows


def test_j3_loading_the_same_file_again_skips_every_row_and_duplicates_nothing(
    api: Client, server: Server, community: Builder
) -> None:
    built = community(units=1, owners=0)
    rows = [("C", "1", "2"), ("C", "2", "3")]
    expect(_load(api, built, rows), 201)
    stored = _stored(server, built)

    again = expect(_load(api, built, rows), 200)

    assert again.json()["units_created"] == 0
    assert [(s["tower"], s["number"]) for s in again.json()["skipped"]] == [("C", "1"), ("C", "2")]
    assert _stored(server, built) == stored


def test_j4_coefficient_changes_touch_only_that_value_and_are_audited_with_who(
    api: Client, server: Server, community: Builder
) -> None:
    built = community(units=3, owners=0)
    admin = _account_id(api, built.admin.headers)
    first = built.units[0]
    unit_before = expect(api.get(f"{built.base}/units/{first}", headers=built.admin.headers), 200)

    one = expect(
        api.patch(
            f"{built.base}/units/{first}",
            headers=built.admin.headers,
            json={"coefficient": "25"},
        ),
        200,
    )
    same = expect(
        api.patch(
            f"{built.base}/units/{first}",
            headers=built.admin.headers,
            json={"coefficient": "25.000000"},
        ),
        200,
    )
    by_file = expect(
        api.patch(
            f"{built.base}/units",
            headers={**built.admin.headers, **CSV},
            content=b"tower,number,coefficient\nA,101,20\nA,102,30\n",
        ),
        200,
    )

    assert one.json()["changed"] is True and one.json()["total_coefficient"] == "85.000000"
    unit_after = one.json()["unit"]
    assert unit_after["coefficient"] == "25.000000"
    assert {k: v for k, v in unit_after.items() if k != "coefficient"} == {
        k: v for k, v in unit_before.json().items() if k != "coefficient"
    }
    assert same.json()["changed"] is False
    assert by_file.json() == {
        "units_updated": 1,
        "unchanged": [{"line": 3, "tower": "A", "number": "102"}],
        "total_coefficient": "75.000000",
    }
    assert [tuple(row) for row in _audit(server, built)] == [
        ("A", "100", Decimal("30.000000"), Decimal("25.000000"), admin),
        ("A", "101", Decimal("30.000000"), Decimal("20.000000"), admin),
    ]
