"""The gate log against PostgreSQL and DynamoDB Local (M10.3): the pending entry is written with
the entry, a job ships it, the three questions are answered by key, and entries without a code
and exits are logged."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session, sessionmaker
from tests.gatehouse.integration.support import GUARD_EMAIL, build, day
from tests.gatehouse.integration.test_temporary_passes import issue_pass
from tests.gatehouse.integration.test_visitor_qrs import Login, World, world

from mi_conjunto.gatehouse.api import DynamoDbGateLog
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock


def pending(session_factory: sessionmaker[Session], w: World) -> list[Any]:
    with session_factory() as session:
        set_community_context(session, w.b.community)
        return list(
            session.execute(
                text("SELECT kind, via, delivered_at, document_hmac FROM gatehouse.gate_event")
            ).all()
        )


def jobs(session_factory: sessionmaker[Session], w: World) -> list[Any]:
    with session_factory() as session:
        set_community_context(session, w.b.community)
        return list(
            session.execute(
                text("SELECT status FROM shared.job WHERE kind = 'gatehouse.ship_gate_event'")
            ).all()
        )


def movements(w: World, headers: dict[str, str] | None = None) -> Any:
    return w.client.get(f"{w.base}/units/{w.b.unit}/movements", headers=headers or w.owner)


def test_an_entry_writes_its_pending_event_and_job_and_a_refusal_writes_neither(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: DynamoDbGateLog,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    token = w.issue().json()["token"]

    assert w.scan(token, document="1020304050").status_code == 200
    assert w.scan(token).status_code == 409  # used: nothing more

    rows = pending(session_factory, w)
    assert [(r.kind, r.via, r.delivered_at) for r in rows] == [("entry", "qr", None)]
    assert rows[0].document_hmac is not None and "1020304050" not in rows[0].document_hmac
    assert [j.status for j in jobs(session_factory, w)] == ["pending"]


def test_the_job_moves_the_event_to_dynamodb_and_the_three_questions_are_answered_by_key(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: DynamoDbGateLog,
    ship_log: Callable[[], None],
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    assert w.scan(w.issue().json()["token"], document="1020304050").status_code == 200
    clock.advance(timedelta(minutes=1))  # events at one instant sort by id: keep the order fixed
    household = w.client.post(
        f"{w.base}/gate/entries",
        json={"gate_id": w.gate, "unit_id": str(w.b.unit), "person_id": str(w.b.household)},
        headers=w.guard,
    )
    assert household.status_code == 200, household.text

    ship_log()

    assert all(r.delivered_at is not None for r in pending(session_factory, w))
    assert [j.status for j in jobs(session_factory, w)] == ["done", "done"]
    by_unit = movements(w).json()
    assert [(m["kind"], m["via"]) for m in by_unit] == [("entry", "household"), ("entry", "qr")]
    assert {m["unit_id"] for m in by_unit} == {str(w.b.unit)}
    assert set(by_unit[0]) == {
        "event_id",
        "gate_id",
        "gate_name",
        "unit_id",
        "kind",
        "via",
        "occurred_at",
    }
    assert {m["gate_name"] for m in by_unit} == {"Main"}
    at_gate = w.client.get(
        f"{w.base}/gates/{w.gate}/movements", params={"day": day(clock)}, headers=w.guard
    ).json()
    assert [m["via"] for m in at_gate] == ["household", "qr"]
    assert {m["gate_name"] for m in at_gate} == {"Main"}
    by_document = w.client.post(
        f"{w.base}/gate/movements/by-document", json={"document": " 1020304050"}, headers=w.guard
    ).json()
    assert [m["via"] for m in by_document] == ["qr"]
    assert {m["gate_name"] for m in by_document} == {"Main"}
    nobody = w.client.post(
        f"{w.base}/gate/movements/by-document", json={"document": "99999999"}, headers=w.guard
    ).json()
    assert nobody == []


def test_shipping_the_same_event_twice_leaves_one_item_per_question(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: DynamoDbGateLog,
    ship_log: Callable[[], None],
) -> None:
    from mi_conjunto.gatehouse.adapters.postgres_repositories import PostgresGateEventRepository
    from mi_conjunto.gatehouse.domain.gate_log import GateEventId

    w = world(client, session_factory, open_account, auth_headers, clock)
    w.scan(w.issue().json()["token"], document="1020304050")
    ship_log()
    with session_factory() as session:
        set_community_context(session, w.b.community)
        repo = PostgresGateEventRepository(session, clock)
        (row,) = session.execute(text("SELECT id FROM gatehouse.gate_event")).all()
        event = repo.get(w.b.community, GateEventId(row.id))
    assert event is not None

    gate_log.put(event)  # a retry after a lost commit

    assert len(movements(w).json()) == 1
    # Delivered, the event no longer holds the HMAC in Postgres: DynamoDB keeps the only copy.
    assert event.document_hmac is None
    hmac = client.app.state.gatehouse_keys.hash_document("1020304050")  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
    assert len(gate_log.of_document(w.b.community, hmac, 10)) == 1


def test_who_may_read_a_units_movements(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: DynamoDbGateLog,
    ship_log: Callable[[], None],
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    w.scan(w.issue().json()["token"])
    ship_log()

    assert movements(w, w.owner).status_code == 200
    assert movements(w, w.guard).status_code == 200
    assert movements(w, w.household).status_code == 403
    assert (
        w.client.get(
            f"{w.base}/gates/{w.gate}/movements", params={"day": day(clock)}, headers=w.owner
        ).status_code
        == 403
    )
    assert (
        w.client.post(
            f"{w.base}/gate/movements/by-document", json={"document": "1020304050"}, headers=w.owner
        ).status_code
        == 403
    )
    assert movements(w, w.guard).json() != []
    assert (
        w.client.get(f"{w.base}/units/{w.b.unit}/movements?limit=0", headers=w.owner).status_code
        == 422
    )


def test_another_communitys_log_is_never_read(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: DynamoDbGateLog,
    ship_log: Callable[[], None],
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    w.scan(w.issue().json()["token"], document="1020304050")
    ship_log()
    other = build(session_factory, open_account, clock, nit="900654321-0", tag="2")
    guard_b = auth_headers(GUARD_EMAIL.replace("@", "2@"))
    base_b = f"/communities/{other.community}"

    foreign_unit = client.get(f"{base_b}/units/{w.b.unit}/movements", headers=guard_b)
    missing_unit = client.get(f"{base_b}/units/{uuid4()}/movements", headers=guard_b)
    assert foreign_unit.status_code == 404  # like a unit that does not exist, no hint
    assert foreign_unit.json() == missing_unit.json()
    assert (
        client.get(
            f"{base_b}/gates/{w.gate}/movements", params={"day": day(clock)}, headers=guard_b
        ).json()
        == []
    )
    assert (
        client.post(
            f"{base_b}/gate/movements/by-document", json={"document": "1020304050"}, headers=guard_b
        ).json()
        == []
    )


def test_a_pass_entry_and_exit_are_logged_and_a_code_must_enter_before_it_leaves(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: DynamoDbGateLog,
    ship_log: Callable[[], None],
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    pass_token = issue_pass(w).json()["token"]
    qr_token = w.issue().json()["token"]

    def leave(token: str) -> Any:
        return client.post(
            f"{w.base}/gate/exits", json={"gate_id": w.gate, "token": token}, headers=w.guard
        )

    assert leave(qr_token).json()["detail"] == {"reason": "not_inside"}  # never came in
    assert w.scan(pass_token).status_code == 200
    assert w.scan(pass_token).status_code == 200  # many entries, each logged
    assert leave(pass_token).json() == {"tower": "A", "number": "101"}
    assert w.scan(qr_token).status_code == 200
    w.void(w.client.get(f"{w.base}/units/{w.b.unit}/visitor-qrs", headers=w.owner).json()[0]["id"])
    assert leave(qr_token).status_code == 200  # a void code still lets its holder leave

    ship_log()

    kinds = [(m["kind"], m["via"]) for m in movements(w).json()]
    assert sorted(kinds) == sorted(
        [("entry", "pass")] * 2 + [("exit", "pass"), ("entry", "qr"), ("exit", "qr")]
    )


def test_household_members_come_and_go_and_strangers_are_refused(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: DynamoDbGateLog,
    ship_log: Callable[[], None],
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    other = build(session_factory, open_account, clock, nit="900654321-0", tag="2")
    who = {"gate_id": w.gate, "unit_id": str(w.b.unit)}

    entered = client.post(
        f"{w.base}/gate/entries", json={**who, "person_id": str(w.b.household)}, headers=w.guard
    )
    left = client.post(
        f"{w.base}/gate/exits", json={**who, "person_id": str(w.b.household)}, headers=w.guard
    )
    stranger = client.post(
        f"{w.base}/gate/entries", json={**who, "person_id": str(other.owner)}, headers=w.guard
    )
    no_unit = client.post(
        f"{w.base}/gate/entries",
        json={**who, "unit_id": str(w.b.owner), "person_id": str(w.b.owner)},
        headers=w.guard,
    )

    assert (entered.json(), left.json()) == (
        {"tower": "A", "number": "101", "visitor_name": None},
        {"tower": "A", "number": "101"},
    )
    assert stranger.status_code == 422
    assert no_unit.status_code == 404
    assert len(pending(session_factory, w)) == 2


def test_an_entry_authorised_by_intercom_stores_the_visitor_and_who_authorised(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: DynamoDbGateLog,
    ship_log: Callable[[], None],
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    body = {
        "gate_id": w.gate,
        "unit_id": str(w.b.unit),
        "visitor_name": "Ana Gil",
        "document": "AB1234",
        "authorised_by": str(w.b.owner),
    }

    ok = client.post(f"{w.base}/gate/entries", json=body, headers=w.guard)
    bad = client.post(
        f"{w.base}/gate/entries", json={**body, "authorised_by": str(w.b.guard)}, headers=w.guard
    )

    assert ok.json() == {"tower": "A", "number": "101", "visitor_name": "Ana Gil"}
    assert bad.status_code == 422
    with session_factory() as session:
        set_community_context(session, w.b.community)
        row = session.execute(
            text(
                "SELECT e.via, e.authorised_by, v.name, v.document FROM gatehouse.gate_event e "
                "JOIN gatehouse.visitor v ON v.id = e.visitor_ref"
            )
        ).one()
    assert (row.via, str(row.authorised_by), row.name, row.document) == (
        "authorized",
        str(w.b.owner),
        "Ana Gil",
        "AB1234",
    )
    ship_log()
    found = client.post(
        f"{w.base}/gate/movements/by-document", json={"document": "ab1234"}, headers=w.guard
    ).json()
    assert [m["via"] for m in found] == ["authorized"]


@pytest.mark.parametrize(
    "body",
    [
        {},  # nothing to go in with
        {"token": "x", "person_id": "00000000-0000-0000-0000-000000000001"},
        {"token": "x", "unit_id": "00000000-0000-0000-0000-000000000001"},
        {"person_id": "00000000-0000-0000-0000-000000000001"},  # no unit
        {"unit_id": "00000000-0000-0000-0000-000000000001", "visitor_name": "Ana"},
        {
            "unit_id": "00000000-0000-0000-0000-000000000001",
            "person_id": "00000000-0000-0000-0000-000000000001",
            "document": "AB1234",
        },
    ],
)
def test_an_entry_names_exactly_one_way_in(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: DynamoDbGateLog,
    body: dict[str, str],
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)

    refused = client.post(
        f"{w.base}/gate/entries", json={"gate_id": w.gate, **body}, headers=w.guard
    )
    refused_exit = client.post(
        f"{w.base}/gate/exits", json={"gate_id": w.gate, **body}, headers=w.guard
    )

    assert refused.status_code == 422
    assert refused_exit.status_code == 422
    assert pending(session_factory, w) == []


def test_the_application_role_cannot_delete_or_rewrite_the_pending_log(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: DynamoDbGateLog,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    w.scan(w.issue().json()["token"])
    for statement in (
        "DELETE FROM gatehouse.gate_event",
        "UPDATE gatehouse.gate_event SET kind = 'exit'",
        "UPDATE gatehouse.gate_event SET occurred_at = occurred_at",
    ):
        with session_factory() as session, pytest.raises(ProgrammingError):
            set_community_context(session, w.b.community)
            session.execute(text(statement))
    with session_factory.begin() as session:  # the one allowed update
        set_community_context(session, w.b.community)
        session.execute(text("UPDATE gatehouse.gate_event SET delivered_at = occurred_at"))
