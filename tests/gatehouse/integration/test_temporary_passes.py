"""Temporary passes over HTTP against PostgreSQL (M10.2): issuing, many entries, the window,
voiding, permissions and tenant isolation."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.gatehouse.integration.support import GUARD_EMAIL, build, day
from tests.gatehouse.integration.test_visitor_qrs import Login, World, world

from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock, local_date


def issue_pass(w: World, name: str = "Ana Gil", ahead: int = 0, headers: Any = None) -> Any:
    return w.client.post(
        f"{w.base}/units/{w.b.unit}/passes",
        json={"visitor_name": name, "first_day": day(w.clock, ahead)},
        headers=headers or w.owner,
    )


def set_pass_days(session_factory: sessionmaker[Session], w: World, days: int) -> None:
    """Writes the community's rules row (every other rule at its default)."""
    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        session.execute(
            text(
                """
                INSERT INTO communities.community_rules (
                    community_id, unit_with_outstanding_items_may_vote, max_proxies_per_person,
                    min_notice_days, temporary_pass_days, tenant_may_enter_lottery,
                    max_people_per_tenant, lottery_frequency)
                VALUES (:c, false, 2, 15, :d, false, 4, 'yearly')
                ON CONFLICT (community_id) DO UPDATE SET temporary_pass_days = :d
                """
            ),
            {"c": w.b.community, "d": days},
        )


def test_a_pass_lets_a_person_in_many_times_and_names_the_unit(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)

    issued = issue_pass(w)
    assert issued.status_code == 201, issued.text
    assert issued.json()["days"] == 1
    token = issued.json()["token"]

    for _ in range(3):
        entry = w.scan(token, document="1020304050")
        assert entry.status_code == 200, entry.text
        assert entry.json() == {"tower": "A", "number": "101", "visitor_name": "Ana Gil"}


def test_a_one_day_pass_stops_working_the_next_day(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    token = issue_pass(w).json()["token"]
    assert w.scan(token).status_code == 200

    w.next_day()

    late = w.scan(token)
    assert (late.status_code, late.json()["detail"]) == (409, {"reason": "expired"})


def test_a_pass_is_not_valid_before_its_first_day(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    token = issue_pass(w, ahead=1).json()["token"]

    early = w.scan(token)
    assert (early.status_code, early.json()["detail"]) == (409, {"reason": "not_yet"})
    w.next_day()
    assert w.scan(token).status_code == 200


def test_the_rule_sets_a_two_day_pass_and_the_pass_keeps_it_after_the_rule_changes(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    set_pass_days(session_factory, w, 2)
    issued = issue_pass(w).json()
    assert issued["days"] == 2
    set_pass_days(session_factory, w, 1)

    w.next_day()
    assert w.scan(issued["token"]).status_code == 200  # day 2 of 2
    w.next_day()
    assert w.scan(issued["token"]).json()["detail"] == {"reason": "expired"}


def test_a_void_pass_is_refused_and_a_second_void_answers_the_same(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    issued = issue_pass(w).json()
    url = f"{w.base}/units/{w.b.unit}/passes/{issued['id']}/void"

    assert client.post(url, headers=w.owner).json()["status"] == "void"
    assert client.post(url, headers=w.owner).status_code == 200
    refused = w.scan(issued["token"])
    assert (refused.status_code, refused.json()["detail"]) == (409, {"reason": "void"})
    missing = f"{w.base}/units/{w.b.unit}/passes/{w.gate}/void"
    assert client.post(missing, headers=w.owner).status_code == 404


def test_the_unit_cannot_hold_more_active_passes_than_its_cap_and_the_day_is_bounded(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)

    assert [issue_pass(w, name=f"V{n}").status_code for n in range(4)] == [201, 201, 201, 409]
    assert issue_pass(w, ahead=-1).status_code == 422
    assert issue_pass(w, ahead=8).status_code == 422
    assert issue_pass(w, name="  ").status_code == 422


def test_household_guards_and_strangers_cannot_issue_list_or_void_but_staff_lists_without_token(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    issued = issue_pass(w).json()
    listing = f"{w.base}/units/{w.b.unit}/passes"

    assert issue_pass(w, headers=w.household).status_code == 403
    assert issue_pass(w, headers=w.guard).status_code == 403
    assert client.get(listing, headers=w.household).status_code == 403
    assert client.get(listing, headers=w.guard).status_code == 403
    assert client.post(f"{listing}/{issued['id']}/void", headers=w.household).status_code == 403
    owner_list = client.get(listing, headers=w.owner).json()
    assert [item["token"] for item in owner_list] == [issued["token"]]


def test_a_visitor_code_token_is_not_a_pass_and_the_other_way_round(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    qr_token = w.issue().json()["token"]
    pass_token = issue_pass(w).json()["token"]

    assert w.scan(qr_token).status_code == 200
    assert w.scan(qr_token).json()["detail"] == {"reason": "used"}
    assert w.scan(pass_token).status_code == 200
    assert w.scan(pass_token).status_code == 200


def test_another_communitys_guard_cannot_use_a_pass_and_nothing_leaks(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    token = issue_pass(w).json()["token"]
    other = build(session_factory, open_account, clock, nit="900654321-0", tag="2")
    guard_b = auth_headers(GUARD_EMAIL.replace("@", "2@"))
    base_b = f"/communities/{other.community}"
    gate_b = client.post(f"{base_b}/gates", json={"name": "Main"}, headers=guard_b).json()["id"]

    scanned = client.post(
        f"{base_b}/gate/entries", json={"gate_id": gate_b, "token": token}, headers=guard_b
    )
    assert scanned.status_code == 404
    other_unit = f"{base_b}/units/{w.b.unit}/passes"
    assert client.get(other_unit, headers=guard_b).status_code in (403, 404)


def test_a_tenant_issues_a_pass_and_loses_it_the_moment_the_tenancy_ends(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    from tests.residents.integration.support import ADMIN, member, people

    w = world(client, session_factory, open_account, auth_headers, clock)
    _, tenant = member(session_factory, open_account, clock, w.b.community, "tenant@example.com")
    today = local_date(clock.now())
    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        tenancy = people(session, clock).register_tenant(
            w.b.community,
            w.b.unit,
            tenant,
            owner_id=w.b.owner,
            start=today,
            end=today + timedelta(days=30),
            by=ADMIN,
        )
    issued = issue_pass(w, headers=auth_headers("tenant@example.com"))
    assert issued.status_code == 201, issued.text
    assert w.scan(issued.json()["token"]).status_code == 200
    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        people(session, clock).close(w.b.community, w.b.unit, tenancy.id, ADMIN)

    refused = w.scan(issued.json()["token"])

    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        {"reason": "issuer_lost_access"},
    )


def test_staff_list_and_void_passes_without_the_working_token(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    from tests.residents.integration.support import GRANTOR, member, roles

    from mi_conjunto.residents.domain.roles import ADMINISTRATOR

    w = world(client, session_factory, open_account, auth_headers, clock)
    issued = issue_pass(w).json()
    _, boss = member(session_factory, open_account, clock, w.b.community, "boss@example.com")
    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        use = roles(session, clock)
        role = use.seed_system_roles(w.b.community)[ADMINISTRATOR]
        use.assign(w.b.community, GRANTOR, boss, role.id, None)
    staff = auth_headers("boss@example.com")
    listing = f"{w.base}/units/{w.b.unit}/passes"

    listed = client.get(listing, headers=staff)

    assert listed.status_code == 200
    assert [(item["id"], item["token"]) for item in listed.json()] == [(issued["id"], None)]
    voided = client.post(f"{listing}/{issued['id']}/void", headers=staff)
    assert voided.status_code == 200 and voided.json()["token"] is None


def test_the_application_role_cannot_delete_or_rewrite_a_pass(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    import pytest
    from sqlalchemy.exc import ProgrammingError

    w = world(client, session_factory, open_account, auth_headers, clock)
    issue_pass(w)
    for statement in (
        "DELETE FROM gatehouse.temporary_pass",
        "UPDATE gatehouse.temporary_pass SET valid_until = valid_until + interval '1 day'",
        "UPDATE gatehouse.temporary_pass SET unit_id = unit_id",
    ):
        with session_factory() as session, pytest.raises(ProgrammingError):
            set_community_context(session, w.b.community)
            session.execute(text(statement))


def test_a_later_scan_with_another_document_keeps_the_first_one(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    token = issue_pass(w).json()["token"]

    assert w.scan(token, document="1020304050").status_code == 200
    assert w.scan(token, document="99887766").status_code == 200

    with session_factory() as session:
        set_community_context(session, w.b.community)
        stored = session.scalar(text("SELECT document FROM gatehouse.visitor"))
    assert stored == "1020304050"


def test_validating_a_pass_answers_in_under_300_ms_at_the_95th_percentile(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    import time

    w = world(client, session_factory, open_account, auth_headers, clock)
    token = issue_pass(w).json()["token"]

    durations: list[float] = []
    for _ in range(60):
        started = time.perf_counter()
        answer = w.scan(token)
        durations.append(time.perf_counter() - started)
        assert answer.status_code == 200, answer.text

    durations.sort()
    assert durations[int(len(durations) * 0.95) - 1] < 0.3
