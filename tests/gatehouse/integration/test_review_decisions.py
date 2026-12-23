"""Decisions approved on 2026-12-09 after the review of M10.2 to M10.4: history since a reader's
relation began, the residents list for the gate, intercom exits, hand-overs in the log, a
household member who always leaves, and the job that queues the pending log again."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.gatehouse.integration.support import build
from tests.gatehouse.integration.test_gate_log import jobs, pending
from tests.gatehouse.integration.test_packages import count, deliver, receive
from tests.gatehouse.integration.test_reactions_and_erasure import staff
from tests.gatehouse.integration.test_visitor_qrs import Login, World, world
from tests.residents.integration.support import ADMIN, member, new_unit, people

from mi_conjunto.gatehouse.api import (
    REQUEUE_STALE_EVENTS,
    DynamoDbGateLog,
    RequeueStaleEventsHandler,
)
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import Job, ManualClock, local_date


def household_entry(w: World) -> None:
    done = w.client.post(
        f"{w.base}/gate/entries",
        json={"gate_id": w.gate, "unit_id": str(w.b.unit), "person_id": str(w.b.household)},
        headers=w.guard,
    )
    assert done.status_code == 200, done.text


def test_a_new_tenant_reads_only_what_happened_since_their_tenancy_began(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: DynamoDbGateLog,
    ship_log: Callable[[], None],
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    household_entry(w)
    assert receive(w, "Before the tenant").status_code == 201
    _, tenant = member(session_factory, open_account, clock, w.b.community, "tenant@example.com")
    today = local_date(clock.now())
    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        people(session, clock).register_tenant(
            w.b.community,
            w.b.unit,
            tenant,
            owner_id=w.b.owner,
            start=today + timedelta(days=1),
            end=today + timedelta(days=30),
            by=ADMIN,
        )
    w.next_day()
    w.next_day()
    household_entry(w)
    assert receive(w, "After the tenant").status_code == 201
    ship_log()
    tenant_headers = auth_headers("tenant@example.com")

    def packages(headers: dict[str, str]) -> list[str]:
        found = client.get(f"{w.base}/units/{w.b.unit}/packages", headers=headers)
        assert found.status_code == 200, found.text
        return [p["description"] for p in found.json()]

    def movements(headers: dict[str, str]) -> int:
        found = client.get(f"{w.base}/units/{w.b.unit}/movements", headers=headers)
        assert found.status_code == 200, found.text
        return len(found.json())

    assert packages(tenant_headers) == ["After the tenant"]
    assert packages(w.owner) == ["After the tenant", "Before the tenant"]
    assert packages(w.guard) == ["After the tenant", "Before the tenant"]
    # Each side of the tenancy's start holds a household entry and a package arrival.
    assert (movements(tenant_headers), movements(w.owner), movements(w.guard)) == (2, 4, 4)


def test_the_gate_lists_the_adults_of_a_unit_and_nothing_else_about_them(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)

    found = client.get(f"{w.base}/units/{w.b.unit}/residents", headers=w.guard)

    assert found.status_code == 200, found.text
    assert all(set(r) == {"person_id", "full_name", "can_authorise"} for r in found.json())
    # Whether they may authorise by intercom, never the kind of relation (author, 2026-12-23).
    assert {r["person_id"]: r["can_authorise"] for r in found.json()} == {
        str(w.b.owner): True,
        str(w.b.household): False,
    }
    assert client.get(f"{w.base}/units/{w.b.unit}/residents", headers=w.owner).status_code == 403
    nobody = client.get(f"{w.base}/units/{uuid4()}/residents", headers=w.guard)
    assert nobody.status_code == 404  # like every unit route: unknown or another community's


def test_the_gate_accepts_exactly_the_authorisers_its_list_announces(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    _, tenant = member(session_factory, open_account, clock, w.b.community, "tenant@example.com")
    today = local_date(clock.now())
    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        people(session, clock).register_tenant(
            w.b.community,
            w.b.unit,
            tenant,
            owner_id=w.b.owner,
            start=today,
            end=today + timedelta(days=30),
            by=ADMIN,
        )

    listed = client.get(f"{w.base}/units/{w.b.unit}/residents", headers=w.guard).json()
    announced = {r["person_id"]: r["can_authorise"] for r in listed}
    accepted = {
        person: client.post(
            f"{w.base}/gate/entries",
            json={
                "gate_id": w.gate,
                "unit_id": str(w.b.unit),
                "visitor_name": "Ana Gil",
                "document": "AB1234",
                "authorised_by": person,
            },
            headers=w.guard,
        ).status_code
        for person in announced
    }

    assert announced == {str(w.b.owner): True, str(tenant): True, str(w.b.household): False}
    assert accepted == {person: 200 if can else 422 for person, can in announced.items()}


def test_the_gate_lists_the_units_of_its_community_without_their_coefficient(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    towerless = new_unit(session_factory, w.b.community, "7", tower="")
    second = new_unit(session_factory, w.b.community, "102")
    elsewhere = build(session_factory, open_account, clock, nit="900654321-0", tag="2")

    found = client.get(f"{w.base}/gate/units", headers=w.guard)

    assert found.status_code == 200, found.text
    assert found.json() == [
        {"id": str(towerless), "tower": "", "number": "7"},
        {"id": str(w.b.unit), "tower": "A", "number": "101"},
        {"id": str(second), "tower": "A", "number": "102"},
    ]
    assert client.get(f"{w.base}/gate/units", headers=w.owner).status_code == 403
    foreign = client.get(f"/communities/{elsewhere.community}/gate/units", headers=w.guard)
    unknown = client.get(f"/communities/{uuid4()}/gate/units", headers=w.guard)
    assert foreign.status_code == unknown.status_code == 404
    assert foreign.json() == unknown.json()


UNIT_READS = ("movements", "residents", "visitor-qrs", "passes", "packages")


def test_every_unit_read_answers_staff_404_for_a_unit_it_lacks_and_a_member_403_first(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: DynamoDbGateLog,  # the movements read the gate log
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    admin = staff(session_factory, open_account, auth_headers, clock, w)  # every permission
    elsewhere = build(session_factory, open_account, clock, nit="900654321-0", tag="2")

    for read in UNIT_READS:
        own = client.get(f"{w.base}/units/{w.b.unit}/{read}", headers=admin)
        foreign = client.get(f"{w.base}/units/{elsewhere.unit}/{read}", headers=admin)
        missing = client.get(f"{w.base}/units/{uuid4()}/{read}", headers=admin)
        assert own.status_code == 200, (read, own.text)
        assert foreign.status_code == missing.status_code == 404, read
        assert foreign.json() == missing.json() == {"detail": "Unit not found"}, read
        # A member with no relation to the id is refused before the unit is looked up, so
        # they never learn whether an id is a unit of their community.
        stranger = client.get(f"{w.base}/units/{uuid4()}/{read}", headers=w.owner)
        assert stranger.status_code == 403, (read, stranger.text)


def test_an_intercom_visitor_leaves_by_document_even_after_the_event_was_delivered(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: DynamoDbGateLog,
    ship_log: Callable[[], None],
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    unit = {"gate_id": w.gate, "unit_id": str(w.b.unit)}
    entered = client.post(
        f"{w.base}/gate/entries",
        json={
            **unit,
            "visitor_name": "Ana Gil",
            "document": "AB1234",
            "authorised_by": str(w.b.owner),
        },
        headers=w.guard,
    )
    assert entered.status_code == 200, entered.text
    ship_log()
    # Delivered: Postgres keeps no copy of the document's HMAC any more.
    assert [r.document_hmac for r in pending(session_factory, w)] == [None]
    clock.advance(timedelta(minutes=5))

    other = client.post(
        f"{w.base}/gate/exits", json={**unit, "document": "ZZ9999"}, headers=w.guard
    )
    left = client.post(
        f"{w.base}/gate/exits", json={**unit, "document": " ab1234"}, headers=w.guard
    )

    assert (other.status_code, other.json()) == (409, {"detail": {"reason": "not_inside"}})
    assert (left.status_code, left.json()) == (200, {"tower": "A", "number": "101"})
    ship_log()
    seen = client.post(
        f"{w.base}/gate/movements/by-document", json={"document": "AB1234"}, headers=w.guard
    ).json()
    assert [(m["kind"], m["via"]) for m in seen] == [
        ("exit", "authorized"),
        ("entry", "authorized"),
    ]


def test_only_an_owner_or_tenant_authorises_an_intercom_entry_and_anyone_may_leave(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    other = build(session_factory, open_account, clock, nit="900654321-0", tag="2")
    unit = {"gate_id": w.gate, "unit_id": str(w.b.unit)}

    by_household = client.post(
        f"{w.base}/gate/entries",
        json={
            **unit,
            "visitor_name": "Ana Gil",
            "document": "AB1234",
            "authorised_by": str(w.b.household),
        },
        headers=w.guard,
    )
    stranger_in = client.post(
        f"{w.base}/gate/entries", json={**unit, "person_id": str(other.owner)}, headers=w.guard
    )
    stranger_out = client.post(
        f"{w.base}/gate/exits", json={**unit, "person_id": str(other.owner)}, headers=w.guard
    )

    assert by_household.status_code == 422
    assert stranger_in.status_code == 422
    assert stranger_out.status_code == 200  # a person must always be able to leave
    assert [(r.kind, r.via) for r in pending(session_factory, w)] == [("exit", "household")]


def test_handing_a_package_over_is_logged_after_its_arrival(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    made = receive(w)
    assert deliver(w, made.json()["id"]).status_code == 200

    assert deliver(w, made.json()["id"]).status_code == 409  # a second one logs nothing
    assert {r.kind for r in pending(session_factory, w)} == {"package", "handover"}
    assert count(session_factory, w, "SELECT count(*) FROM gatehouse.gate_event") == 2


def test_the_job_queues_again_only_what_stayed_pending_for_long(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: DynamoDbGateLog,
    ship_log: Callable[[], None],
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    household_entry(w)
    handler = RequeueStaleEventsHandler(clock)

    def run() -> None:
        with session_factory.begin() as session:
            handler(session, Job(uuid4(), None, REQUEUE_STALE_EVENTS, {}, 1))

    run()  # fresh: its own job is still on its way
    assert len(jobs(session_factory, w)) == 1

    clock.advance(timedelta(minutes=31))
    run()  # the first job's retries are over: queued again
    assert len(jobs(session_factory, w)) == 2

    ship_log()  # both jobs ship it once; the second finds it delivered
    assert all(r.delivered_at is not None for r in pending(session_factory, w))
    run()
    assert len(jobs(session_factory, w)) == 2  # delivered: nothing to queue
    with session_factory() as session:
        successors = session.scalar(
            text("SELECT count(*) FROM shared.job WHERE kind = :k"), {"k": REQUEUE_STALE_EVENTS}
        )
    assert successors == 3  # every run queued the next one
