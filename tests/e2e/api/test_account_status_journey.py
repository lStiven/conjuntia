"""Phase 2, J10: a unit's outstanding items, one by one and by CSV, as staff and the owner see
them, with a retried file answered from its idempotency key and every item kept as history."""

from __future__ import annotations

from collections.abc import Callable

from httpx2 import Client, Response
from sqlalchemy import text
from tests.e2e.conftest import Server
from tests.e2e.helpers import Community, expect

Builder = Callable[..., Community]
CSV = {"Content-Type": "text/csv"}


def _stored(server: Server, built: Community) -> tuple[int, int]:
    """(items, items still open) of the community, read as the owner."""
    with server.owner_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT count(*) AS total, count(*) FILTER (WHERE valid_until IS NULL) AS open "
                "FROM account_status.outstanding_item WHERE community_id = :c"
            ),
            {"c": built.id},
        ).one()
    return int(row.total), int(row.open)


def _file(api: Client, built: Community, path: str, body: str, key: str) -> Response:
    return api.post(
        f"{built.base}/account-status/{path}",
        headers={**built.admin.headers, **CSV, "Idempotency-Key": key},
        content=body.encode(),
    )


def test_j10_items_open_and_close_one_by_one_and_by_file_and_the_owner_sees_the_standing(
    api: Client, server: Server, community: Builder
) -> None:
    built = community(units=2, owners=2)
    first, second = built.units
    owner, neighbour = built.owners[first], built.owners[second]
    base = f"{built.base}/account-status"
    standing = f"{base}/units/{first}/standing"

    marked = expect(
        api.post(
            f"{base}/units/{first}/items",
            headers=built.admin.headers,
            json={"kind": "fine", "reason": "Ruido", "incurred_on": "2026-11-01"},
        ),
        201,
    ).json()
    in_arrears = expect(api.get(standing, headers=owner.headers), 200).json()
    next_door = api.get(standing, headers=neighbour.headers)
    closed = api.post(f"{base}/items/{marked['id']}/close", headers=built.admin.headers)
    closed_again = api.post(f"{base}/items/{marked['id']}/close", headers=built.admin.headers)
    clean = expect(api.get(standing, headers=owner.headers), 200).json()

    assert marked["opened_by_platform"] is False
    assert in_arrears == {
        "unit_id": str(first),
        "in_good_standing": False,
        "open_items": [{"kind": "fine", "incurred_on": "2026-11-01"}],
    }
    assert next_door.status_code == 403  # another unit's owner does not learn it
    assert closed.status_code == 200 and closed.json()["valid_until"] is not None
    assert closed_again.status_code == 409
    assert clean == {"unit_id": str(first), "in_good_standing": True, "open_items": []}

    opening = (
        "tower,number,kind,reason,incurred_on\n"
        "A,100,administration_fee,Marzo,\nA,101,fine,Mascota,\n"
    )
    opened = _file(api, built, "items", opening, "open-1")
    replayed = _file(api, built, "items", opening, "open-1")  # the answer was lost; sent again
    after_open = _stored(server, built)
    closing = "tower,number,kind\nA,100,administration_fee\nA,101,\nA,101,\n"
    closed_file = _file(api, built, "items/close", closing, "close-1")

    assert (opened.status_code, opened.json()) == (201, {"items_opened": 2})
    assert (replayed.status_code, replayed.json()) == (201, {"items_opened": 2})
    assert replayed.headers.get("Idempotent-Replayed") == "true"
    assert after_open == (3, 2)  # the replay opened nothing
    assert closed_file.status_code == 200, closed_file.text
    assert closed_file.json() == {
        "items_closed": 2,
        "skipped": [{"line": 4, "reason": "The unit has nothing open"}],
    }
    assert _stored(server, built) == (3, 0)  # all closed, none deleted
