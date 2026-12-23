"""Outstanding items over HTTP and the question other modules ask, against PostgreSQL (M9.1)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from tests.residents.integration.support import (
    BEA,
    GRANTOR,
    make_administrator,
    member,
    new_community,
    new_unit,
    people,
    roles,
)

from mi_conjunto.account_status.api import in_good_standing
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.domain.person import DocumentType
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

ROOT = "root@example.com"
FINE = {"kind": "fine", "reason": "Noise after midnight"}


def items_url(community: UUID, unit: UUID) -> str:
    return f"/communities/{community}/account-status/units/{unit}/items"


def close_url(community: UUID, item: str) -> str:
    return f"/communities/{community}/account-status/items/{item}/close"


def administrator(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
    community: CommunityId,
) -> None:
    _, person = member(session_factory, open_account, clock, community, BEA)
    make_administrator(session_factory, clock, community, person)


def standing(
    session_factory: sessionmaker[Session],
    community: CommunityId,
    units: list[UnitId],
    clock: ManualClock,
    delta: timedelta = timedelta(0),
) -> set[UnitId]:
    with session_factory.begin() as session:
        set_community_context(session, community)
        return set(in_good_standing(session, community, units, clock.now() + delta))


def test_an_administrator_marks_lists_and_closes_an_item(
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

    created = client.post(items_url(community, unit), json=FINE, headers=headers)

    assert created.status_code == 201, created.text
    item = created.json()
    assert item["kind"] == "fine"
    assert item["valid_until"] is None
    assert item["incurred_on"] == "2026-03-01"  # today in Bogotá, since none was typed
    listed = client.get(items_url(community, unit), headers=headers)
    assert [row["id"] for row in listed.json()] == [item["id"]]

    clock.advance(timedelta(days=2))
    closed = client.post(close_url(community, item["id"]), headers=auth_headers(BEA))

    assert closed.status_code == 200, closed.text
    assert closed.json()["valid_until"] is not None
    assert closed.json()["closed_by"] == item["opened_by"]
    [after] = client.get(items_url(community, unit), headers=auth_headers(BEA)).json()
    assert after["valid_until"] == closed.json()["valid_until"]


def test_the_platform_administrator_passes_too(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    open_account(ROOT, administrator=True)

    created = client.post(items_url(community, unit), json=FINE, headers=auth_headers(ROOT))

    assert created.status_code == 201


def test_the_status_at_a_past_instant_never_changes(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    """A unit that gets into good standing after an instant still shows outstanding items at that
    instant, and an item recorded later does not appear in an earlier answer."""
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    administrator(session_factory, open_account, clock, community)
    before_marking = clock.now()
    clock.advance(timedelta(days=1))
    item = client.post(items_url(community, unit), json=FINE, headers=auth_headers(BEA)).json()
    marked = clock.now()
    clock.advance(timedelta(days=10))
    cutoff = clock.now()  # an assembly or a lottery asks as of this instant
    clock.advance(timedelta(days=5))
    closed = client.post(close_url(community, item["id"]), headers=auth_headers(BEA)).json()
    closed_at = clock.now()
    assert closed["valid_until"].startswith(closed_at.isoformat()[:19])
    clock.advance(timedelta(days=5))

    def good(at_offset: timedelta) -> bool:
        return unit in standing(session_factory, community, [unit], clock, at_offset)

    now = clock.now()
    assert good(before_marking - now)  # before it was recorded
    assert not good(marked - now)  # the instant it was recorded
    assert not good(cutoff - now)  # settled later, still owed at the cutoff
    assert not good(closed_at - now - timedelta(microseconds=1))
    assert good(closed_at - now)  # half-open: the closing instant is already clean
    assert good(timedelta(0))


def test_a_unit_with_two_open_items_is_clean_only_when_both_are_closed(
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
    fee = client.post(
        items_url(community, unit),
        json={"kind": "administration_fee", "reason": "March"},
        headers=headers,
    ).json()
    fine = client.post(items_url(community, unit), json=FINE, headers=headers).json()
    clock.advance(timedelta(hours=1))

    client.post(close_url(community, fee["id"]), headers=auth_headers(BEA))
    assert unit not in standing(session_factory, community, [unit], clock)
    client.post(close_url(community, fine["id"]), headers=auth_headers(BEA))
    assert unit in standing(session_factory, community, [unit], clock)


def test_an_unknown_unit_or_another_communitys_is_never_in_good_standing(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    mine = new_community(session_factory)
    other = new_community(session_factory, "800197268-4")
    own_unit = new_unit(session_factory, mine)
    foreign_unit = new_unit(session_factory, other)

    answer = standing(session_factory, mine, [own_unit, foreign_unit, UnitId(uuid4())], clock)

    assert answer == {own_unit}


def test_what_each_caller_may_do(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    other = new_community(session_factory, "800197268-4")
    unit = new_unit(session_factory, community)
    administrator(session_factory, open_account, clock, community)
    _, guard = member(session_factory, open_account, clock, community, "guard@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = roles(session, clock)
        use.assign(community, GRANTOR, guard, use.seed_system_roles(community)["guard"].id, None)
    open_account("stranger@example.com")
    url = items_url(community, unit)

    assert client.post(url, json=FINE).status_code == 401
    assert client.post(url, json=FINE, headers=auth_headers("guard@example.com")).status_code == 403
    assert client.get(url, headers=auth_headers("guard@example.com")).status_code == 403
    assert (
        client.post(url, json=FINE, headers=auth_headers("stranger@example.com")).status_code == 404
    )
    # Another community's unit answers like a missing one.
    foreign = new_unit(session_factory, other)
    admin = auth_headers(BEA)
    assert client.post(items_url(community, foreign), json=FINE, headers=admin).status_code == 404
    assert client.get(items_url(community, uuid4()), headers=admin).status_code == 404


def test_invalid_items_are_refused_and_leave_nothing(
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
    url = items_url(community, unit)
    bodies: list[dict[str, Any]] = [
        {**FINE, "reason": "   "},
        {**FINE, "reason": "x" * 201},
        {**FINE, "kind": "interest"},
        {**FINE, "incurred_on": "2026-03-02"},  # tomorrow in Bogotá
        {"reason": "No kind"},
    ]

    for body in bodies:
        assert client.post(url, json=body, headers=headers).status_code == 422, body

    assert client.get(url, headers=headers).json() == []
    assert standing(session_factory, community, [unit], clock) == {unit}


def test_closing_twice_or_closing_what_is_not_there_is_refused(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    other = new_community(session_factory, "800197268-4")
    unit = new_unit(session_factory, community)
    administrator(session_factory, open_account, clock, community)
    headers = auth_headers(BEA)
    item = client.post(items_url(community, unit), json=FINE, headers=headers).json()

    assert client.post(close_url(community, item["id"]), headers=headers).status_code == 200
    assert client.post(close_url(community, item["id"]), headers=headers).status_code == 409
    assert client.post(close_url(community, str(uuid4())), headers=headers).status_code == 404
    # The same item through another community is not found.
    open_account("other@example.com", administrator=True)
    stranger = auth_headers("other@example.com")
    assert client.post(close_url(other, item["id"]), headers=stranger).status_code == 404


def test_the_list_is_newest_first_and_a_debt_of_last_month_does_not_rewrite_last_week(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    administrator(session_factory, open_account, clock, community)
    last_week = clock.now()
    clock.advance(timedelta(days=7))
    url = items_url(community, unit)
    first = client.post(url, json=FINE, headers=auth_headers(BEA)).json()
    clock.advance(timedelta(days=1))
    # Recorded now for a debt of last month: it counts from now, not from the debt's date.
    second = client.post(
        url,
        json={"kind": "other", "reason": "Old debt", "incurred_on": "2026-02-01"},
        headers=auth_headers(BEA),
    ).json()

    listed = client.get(url, headers=auth_headers(BEA)).json()

    assert [row["id"] for row in listed] == [second["id"], first["id"]]
    assert second["incurred_on"] == "2026-02-01"
    assert unit in standing(session_factory, community, [unit], clock, last_week - clock.now())


def test_who_acted_as_the_platform_is_recorded(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    open_account(ROOT, administrator=True)
    root = auth_headers(ROOT)
    # The platform changes a community only while it has no administrator (author, 2026-12-15).
    by_platform = client.post(items_url(community, unit), json=FINE, headers=root).json()
    to_close = client.post(items_url(community, unit), json=FINE, headers=root).json()
    closed = client.post(close_url(community, to_close["id"]), headers=root).json()

    administrator(session_factory, open_account, clock, community)
    by_staff = client.post(items_url(community, unit), json=FINE, headers=auth_headers(BEA)).json()
    refused = client.post(close_url(community, by_staff["id"]), headers=root)

    assert (by_staff["opened_by_platform"], by_platform["opened_by_platform"]) == (False, True)
    assert (by_staff["closed_by_platform"], closed["closed_by_platform"]) == (False, True)
    assert refused.status_code == 403  # from then on it only reads


def test_each_item_names_who_opened_and_closed_it_and_never_the_platform(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    url = items_url(community, unit)
    open_account(ROOT, administrator=True)
    root = auth_headers(ROOT)
    by_platform = client.post(url, json=FINE, headers=root).json()
    administrator(session_factory, open_account, clock, community)
    # The platform's account becomes a person here later, and what it did as the platform stays
    # unnamed; Bea's is another person, under another name, in another community.
    elsewhere = new_community(session_factory, nit="900123457-5")
    for place, email, full_name, document in (
        (community, ROOT, "Rosa Plata", "99887755"),
        (elsewhere, BEA, "Beatriz Ajena", "99887766"),
    ):
        with session_factory.begin() as session:
            set_community_context(session, place)
            person = people(session, clock).register_person(
                place,
                UUID(int=1),
                full_name=full_name,
                document_type=DocumentType.CC,
                document_number=document,
                is_minor=False,
                email=email,
                link_account=True,
            )
        assert person.account_id is not None
    bea = auth_headers(BEA)

    marked = client.post(url, json=FINE, headers=bea).json()
    closed = client.post(close_url(community, by_platform["id"]), headers=bea).json()
    listed = {row["id"]: row for row in client.get(url, headers=bea).json()}

    assert (marked["opened_by_name"], marked["closed_by_name"]) == ("Bea Ruiz", None)
    assert (closed["opened_by_name"], closed["closed_by_name"]) == (None, "Bea Ruiz")
    assert listed == {marked["id"]: marked, closed["id"]: closed}


def test_a_guard_may_not_close_and_other_communities_look_like_missing_ones(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    other = new_community(session_factory, "800197268-4")
    unit = new_unit(session_factory, community)
    foreign = new_unit(session_factory, other)
    administrator(session_factory, open_account, clock, community)
    _, guard = member(session_factory, open_account, clock, community, "guard@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = roles(session, clock)
        use.assign(community, GRANTOR, guard, use.seed_system_roles(community)["guard"].id, None)
    item = client.post(items_url(community, unit), json=FINE, headers=auth_headers(BEA)).json()

    refused = client.post(
        close_url(community, item["id"]), headers=auth_headers("guard@example.com")
    )
    assert refused.status_code == 403
    missing = client.get(items_url(community, uuid4()), headers=auth_headers(BEA))
    foreign_unit = client.get(items_url(community, foreign), headers=auth_headers(BEA))
    assert (foreign_unit.status_code, foreign_unit.json()) == (404, missing.json())


def test_a_reason_pasted_from_a_spreadsheet_is_accepted_and_hidden_characters_are_not(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    administrator(session_factory, open_account, clock, community)
    url = items_url(community, unit)
    headers = auth_headers(BEA)

    ok = client.post(url, json={**FINE, "reason": "Cuota\u00a0marzo"}, headers=headers)
    bad = client.post(url, json={**FINE, "reason": "zero​width"}, headers=headers)

    assert ok.status_code == 201
    assert bad.status_code == 422
    assert "control" in bad.json()["detail"]


def test_a_naive_instant_is_refused(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    naive = datetime(2026, 3, 1, 15)  # noqa: DTZ001 - naive on purpose
    naive = datetime(2026, 3, 1, 15)  # noqa: DTZ001 - naive on purpose
    with session_factory.begin() as session:
        set_community_context(session, community)
        with pytest.raises(ValueError, match="timezone-aware"):
            in_good_standing(session, community, [unit], naive)
