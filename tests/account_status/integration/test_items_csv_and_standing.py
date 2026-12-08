"""The CSV files that open and close items, and what a resident learns about their unit (M9.2)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any, cast
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.residents.integration.support import (
    ADMIN,
    BEA,
    GRANTOR,
    make_administrator,
    member,
    new_community,
    new_unit,
    people,
    roles,
)

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock, local_date

CSV = {"Content-Type": "text/csv"}
OPEN_HEADER = "tower,number,kind,reason,incurred_on\n"
CLOSE_HEADER = "tower,number,kind\n"


def base(community: UUID) -> str:
    return f"/communities/{community}/account-status"


def administrator(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
    community: CommunityId,
) -> None:
    _, person = member(session_factory, open_account, clock, community, BEA)
    make_administrator(session_factory, clock, community, person)


def post_csv(client: TestClient, url: str, body: str, headers: dict[str, str], **extra: str) -> Any:
    return client.post(url, content=body.encode(), headers={**headers, **CSV, **extra})


def stored_items(session_factory: sessionmaker[Session], community: CommunityId) -> int:
    with session_factory.begin() as session:
        set_community_context(session, community)
        return int(
            session.execute(
                text("SELECT count(*) FROM account_status.outstanding_item")
            ).scalar_one()
        )


def test_one_file_opens_the_items_of_many_units_and_another_closes_them(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    first, second = (
        new_unit(session_factory, community),
        new_unit(session_factory, community, "102"),
    )
    administrator(session_factory, open_account, clock, community)

    opened = post_csv(
        client,
        f"{base(community)}/items",
        OPEN_HEADER
        + "A,101,fine,Noise,2026-02-01\nA,101,administration_fee,March,\nA,102,other,Pending,\n",
        auth_headers(BEA),
    )

    assert opened.status_code == 201, opened.text
    assert opened.json() == {"items_opened": 3}
    clock.advance(timedelta(days=1))
    closed = post_csv(
        client,
        f"{base(community)}/items/close",
        CLOSE_HEADER + "A,101,fine\nA,102,\nA,102,\n",
        auth_headers(BEA),
    )

    assert closed.status_code == 200, closed.text
    assert closed.json() == {
        "items_closed": 2,
        "skipped": [{"line": 4, "reason": "The unit has nothing open"}],
    }
    still = client.get(f"{base(community)}/units/{first}/items", headers=auth_headers(BEA)).json()
    assert sorted(i["kind"] for i in still if i["valid_until"] is None) == ["administration_fee"]
    assert all(
        i["valid_until"] is not None
        for i in client.get(
            f"{base(community)}/units/{second}/items", headers=auth_headers(BEA)
        ).json()
    )


def test_a_file_with_a_bad_row_or_an_unknown_unit_records_nothing(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    new_unit(session_factory, community)
    administrator(session_factory, open_account, clock, community)
    url = f"{base(community)}/items"
    opened_first = post_csv(client, url, OPEN_HEADER + "A,101,fine,Real,\n", auth_headers(BEA))
    assert opened_first.status_code == 201

    unknown = post_csv(
        client, url, OPEN_HEADER + "A,101,fine,Ok,\nZ,999,fine,Ghost tower,\n", auth_headers(BEA)
    )
    bad = post_csv(
        client,
        url,
        OPEN_HEADER + "A,101,fine,Secret name,\nA,101,bogus,Secret name,\n",
        auth_headers(BEA),
    )
    future = post_csv(client, url, OPEN_HEADER + "A,101,fine,Ok,2999-01-01\n", auth_headers(BEA))

    assert unknown.status_code == 422
    assert unknown.json()["detail"]["errors"] == [
        {"line": 3, "message": "The unit does not exist in this community"}
    ]
    assert bad.status_code == 422
    assert "Secret name" not in bad.text
    assert future.status_code == 422
    assert stored_items(session_factory, community) == 1  # only the one opened above
    closing = post_csv(client, f"{url}/close", CLOSE_HEADER + "A,101,\nZ,999,\n", auth_headers(BEA))
    assert closing.status_code == 422  # an unknown unit is a mistake, not a skip
    with session_factory.begin() as session:  # and 101's item is still open
        set_community_context(session, community)
        still_open = session.execute(
            text("SELECT count(*) FROM account_status.outstanding_item WHERE valid_until IS NULL")
        ).scalar_one()
    assert still_open == 1


def test_the_files_are_checked_before_anything_is_read(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    new_unit(session_factory, community)
    administrator(session_factory, open_account, clock, community)
    url = f"{base(community)}/items"
    headers = auth_headers(BEA)
    cast(FastAPI, client.app).state.units_csv_max_rows = 2

    wrong_type = client.post(url, content=b"x", headers={**headers, "Content-Type": "text/plain"})
    wrong_charset = post_csv(
        client, url, OPEN_HEADER, headers, **{"Content-Type": "text/csv; charset=latin-1"}
    )
    wrong_header = post_csv(client, url, CLOSE_HEADER + "A,101,fine\n", headers)
    empty = post_csv(client, url, OPEN_HEADER, headers)
    too_many = post_csv(client, url, OPEN_HEADER + "A,101,fine,a,\n" * 3, headers)
    too_big = client.post(url, content=b"x" * (2 * 1024 * 1024 + 1), headers={**headers, **CSV})

    assert wrong_type.status_code == 415
    assert wrong_charset.status_code == 415
    assert wrong_header.status_code == 422
    assert empty.status_code == 422
    assert too_many.status_code == 413
    assert too_big.status_code == 413
    for path in ("items", "items/close"):  # above the JSON limit, below the CSV one
        between = client.post(
            f"{base(community)}/{path}", content=b"x" * (1_500_000), headers={**headers, **CSV}
        )
        assert between.status_code == 422, path  # it reached the route and was read
    assert stored_items(session_factory, community) == 0


def test_only_units_manage_uses_the_files_and_other_communities_units_do_not_exist(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    other = new_community(session_factory, "800197268-4")
    new_unit(session_factory, community)
    new_unit(session_factory, other, "777")
    administrator(session_factory, open_account, clock, community)
    _, guard = member(session_factory, open_account, clock, community, "guard@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = roles(session, clock)
        use.assign(community, GRANTOR, guard, use.seed_system_roles(community)["guard"].id, None)
    url = f"{base(community)}/items"

    refused = post_csv(
        client, url, OPEN_HEADER + "A,101,fine,Ok,\n", auth_headers("guard@example.com")
    )
    other_units = post_csv(client, url, OPEN_HEADER + "A,777,fine,Ok,\n", auth_headers(BEA))

    assert refused.status_code == 403
    assert other_units.status_code == 422
    assert stored_items(session_factory, community) == 0
    assert stored_items(session_factory, other) == 0


def test_owner_and_tenant_learn_whether_their_unit_is_in_arrears_and_nobody_else_does(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    neighbour = new_unit(session_factory, community, "102")
    administrator(session_factory, open_account, clock, community)
    _, owner = member(session_factory, open_account, clock, community, "owner@example.com")
    _, tenant = member(session_factory, open_account, clock, community, "tenant@example.com")
    _, child = member(session_factory, open_account, clock, community, "kid@example.com")
    today = local_date(clock.now())
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session, clock)
        use.register_owner(community, unit, owner, ADMIN)
        use.register_tenant(
            community,
            unit,
            tenant,
            owner_id=owner,
            start=today,
            end=today + timedelta(days=30),
            by=ADMIN,
        )
        use.register_household(community, unit, child, sponsor_id=tenant, by=ADMIN)
    url = f"{base(community)}/units/{unit}/standing"
    assert client.get(url, headers=auth_headers("owner@example.com")).json()["in_good_standing"]

    marked = client.post(
        f"{base(community)}/units/{unit}/items",
        json={"kind": "fine", "reason": "Noise by Pedro Pérez"},
        headers=auth_headers(BEA),
    )
    assert marked.status_code == 201

    for who in ("owner@example.com", "tenant@example.com"):
        seen = client.get(url, headers=auth_headers(who))
        assert seen.status_code == 200
        assert seen.json()["in_good_standing"] is False
        assert seen.json()["open_items"] == [{"kind": "fine", "incurred_on": str(today)}]
        assert "Pedro" not in seen.text  # the reason is free text and stays with the staff
    assert client.get(url, headers=auth_headers("kid@example.com")).status_code == 403
    next_door = f"{base(community)}/units/{neighbour}/standing"
    assert client.get(next_door, headers=auth_headers("owner@example.com")).status_code == 403
    staff = client.get(url, headers=auth_headers(BEA))
    assert staff.status_code == 200 and staff.json()["in_good_standing"] is False

    client.post(f"{base(community)}/items/{marked.json()['id']}/close", headers=auth_headers(BEA))
    after = client.get(url, headers=auth_headers("owner@example.com")).json()
    assert after == {"unit_id": str(unit), "in_good_standing": True, "open_items": []}
    unknown = client.get(
        f"{base(community)}/units/{UUID(int=5)}/standing",
        headers=auth_headers(BEA),
    )
    assert unknown.status_code == 404


def test_no_connection_is_held_while_the_file_streams_in(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    """A slow upload must not hold a pooled connection: a handful of them would starve every
    other community (communities `CLAUDE.md`, "Two phases")."""
    community = new_community(session_factory)
    new_unit(session_factory, community)
    administrator(session_factory, open_account, clock, community)
    pool = session_factory.kw["bind"].pool
    held: list[int] = []

    def body() -> Any:
        yield OPEN_HEADER.encode()
        held.append(pool.checkedout())  # the request is in flight, the guard has answered
        yield b"A,101,fine,Ok,\n"

    for path in ("items", "items/close"):
        held.clear()
        client.post(
            f"{base(community)}/{path}", content=body(), headers={**auth_headers(BEA), **CSV}
        )
        assert held == [0], path


def unit_ids(session_factory: sessionmaker[Session], community: CommunityId) -> list[UUID]:
    with session_factory.begin() as session:
        set_community_context(session, community)
        rows = session.execute(text("SELECT id FROM communities.unit")).scalars()
        return list(rows)


def keyed(headers: dict[str, str], key: str) -> dict[str, str]:
    return {**headers, "Idempotency-Key": key}


def test_the_same_file_sent_again_with_its_key_answers_the_same_and_changes_nothing(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    administrator(session_factory, open_account, clock, community)
    headers = auth_headers(BEA)
    body = OPEN_HEADER + "A,101,fine,Noise,\nA,101,other,Pending,\n"
    url = f"{base(community)}/items"

    first = post_csv(client, url, body, keyed(headers, "march-1"))
    again = post_csv(client, url, body, keyed(headers, "march-1"))
    other_key = post_csv(client, url, body, keyed(headers, "march-2"))
    without_key = post_csv(client, url, body, headers)

    assert (first.status_code, first.json()) == (201, {"items_opened": 2})
    assert "idempotent-replayed" not in first.headers
    assert (again.status_code, again.json()) == (201, {"items_opened": 2})
    assert again.headers["idempotent-replayed"] == "true"
    assert other_key.status_code == without_key.status_code == 201
    assert stored_items(session_factory, community) == 6  # the replay added nothing
    del unit


def test_a_retried_closing_file_does_not_close_the_debt_recorded_in_between(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    administrator(session_factory, open_account, clock, community)
    headers = auth_headers(BEA)
    post_csv(client, f"{base(community)}/items", OPEN_HEADER + "A,101,fine,Old,\n", headers)
    closing = CLOSE_HEADER + "A,101,fine\n"
    url = f"{base(community)}/items/close"

    first = post_csv(client, url, closing, keyed(headers, "close-1"))
    client.post(
        f"{base(community)}/units/{unit}/items",
        json={"kind": "fine", "reason": "New"},
        headers=headers,
    )
    retried = post_csv(client, url, closing, keyed(headers, "close-1"))

    assert first.json()["items_closed"] == 1
    assert retried.json() == first.json()  # the answer of the first run, not a second closing
    assert retried.headers["idempotent-replayed"] == "true"
    standing = client.get(f"{base(community)}/units/{unit}/standing", headers=headers).json()
    assert standing["in_good_standing"] is False  # the new fine is still open


def test_a_key_is_for_one_file_and_a_rejected_file_does_not_consume_it(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    other = new_community(session_factory, "800197268-4")
    new_unit(session_factory, community)
    new_unit(session_factory, other)
    administrator(session_factory, open_account, clock, community)
    headers = auth_headers(BEA)
    url = f"{base(community)}/items"

    rejected = post_csv(client, url, OPEN_HEADER + "Z,9,fine,Ghost,\n", keyed(headers, "k"))
    corrected = post_csv(client, url, OPEN_HEADER + "A,101,fine,Real,\n", keyed(headers, "k"))
    different = post_csv(client, url, OPEN_HEADER + "A,101,other,Else,\n", keyed(headers, "k"))
    as_closing = post_csv(client, f"{url}/close", CLOSE_HEADER + "A,101,\n", keyed(headers, "k"))
    bad_key = post_csv(client, url, OPEN_HEADER + "A,101,fine,Real,\n", keyed(headers, "no good!"))

    assert rejected.status_code == 422
    assert corrected.status_code == 201  # the rejected attempt left the key free
    assert different.status_code == 409
    assert different.json() == {"detail": "This key was used for a different file"}
    assert as_closing.status_code == 409
    assert as_closing.json() == different.json()
    # The refused closing file did not run: the unit still has its open item.
    unit_id = next(iter(unit_ids(session_factory, community)))
    standing = client.get(f"{base(community)}/units/{unit_id}/standing", headers=headers).json()
    assert standing["in_good_standing"] is False
    assert bad_key.status_code == 422
    assert stored_items(session_factory, community) == 1
    # Keys belong to a community: the same key elsewhere is a new one.
    open_account("root@example.com", administrator=True)
    elsewhere = post_csv(
        client,
        f"{base(other)}/items",
        OPEN_HEADER + "A,101,fine,Real,\n",
        keyed(auth_headers("root@example.com"), "k"),
    )
    assert elsewhere.status_code == 201
