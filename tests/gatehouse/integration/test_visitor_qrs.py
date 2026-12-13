"""Visitor QR codes over HTTP against PostgreSQL (M10.1): issuing, the entry check, voiding,
permissions and tenant isolation."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.gatehouse.integration.support import (
    GUARD_EMAIL,
    HOUSEHOLD,
    OWNER,
    Building,
    build,
    day,
)

from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

Headers = dict[str, str]
Login = Callable[..., Headers]


class World:
    def __init__(
        self,
        client: TestClient,
        building: Building,
        clock: ManualClock,
        login: Login,
    ) -> None:
        self.client = client
        self.b = building
        self.clock = clock
        self.login = login
        self.owner = login(OWNER)
        self.household = login(HOUSEHOLD)
        self.guard = login(GUARD_EMAIL)
        self.base = f"/communities/{building.community}"
        self.gate = self.client.post(
            f"{self.base}/gates", json={"name": "Main"}, headers=self.guard
        ).json()["id"]

    def next_day(self) -> None:
        """Moves the clock a day and signs in again: access tokens expire with it."""
        self.clock.advance(timedelta(days=1))
        self.owner = self.login(OWNER)
        self.guard = self.login(GUARD_EMAIL)

    def issue(
        self, name: str = "Juan Pérez", ahead: int = 0, headers: Headers | None = None
    ) -> Any:
        return self.client.post(
            f"{self.base}/units/{self.b.unit}/visitor-qrs",
            json={"visitor_name": name, "valid_on": day(self.clock, ahead)},
            headers=headers or self.owner,
        )

    def scan(self, token: str, document: str | None = None, gate: str | None = None) -> Any:
        body: dict[str, Any] = {"gate_id": gate or self.gate, "token": token}
        if document:
            body["document"] = document
        return self.client.post(f"{self.base}/gate/entries", json=body, headers=self.guard)

    def void(self, qr_id: str, headers: Headers | None = None) -> Any:
        return self.client.post(
            f"{self.base}/units/{self.b.unit}/visitor-qrs/{qr_id}/void",
            headers=headers or self.owner,
        )


def world(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> World:
    building = build(session_factory, open_account, clock)
    return World(client, building, clock, auth_headers)


def test_an_owner_issues_a_code_and_the_gate_lets_one_person_in_once(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)

    issued = w.issue()
    assert issued.status_code == 201, issued.text
    token = issued.json()["token"]

    first = w.scan(token, document="1020304050")
    assert first.status_code == 200, first.text
    assert first.json() == {"tower": "A", "number": "101", "visitor_name": "Juan Pérez"}
    second = w.scan(token)
    assert second.status_code == 409
    assert second.json()["detail"] == {"reason": "used"}
    with session_factory() as session:
        set_community_context(session, w.b.community)
        row = session.execute(text("SELECT document, document_hmac FROM gatehouse.visitor")).one()
    assert row.document == "1020304050"
    assert row.document_hmac is not None
    assert row.document_hmac != "1020304050"


def test_the_list_says_when_a_code_was_used(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    used = w.issue("Ana Gil").json()
    unused = w.issue("Luis Paz").json()
    assert used["entered_at"] is None
    clock.advance(timedelta(minutes=5))
    scanned_at = clock.now()
    assert w.scan(used["token"]).status_code == 200

    listed = {
        item["id"]: item["entered_at"]
        for item in client.get(f"{w.base}/units/{w.b.unit}/visitor-qrs", headers=w.owner).json()
    }
    voided = w.void(used["id"]).json()

    assert datetime.fromisoformat(listed[used["id"]]) == scanned_at
    assert listed[unused["id"]] is None
    assert datetime.fromisoformat(voided["entered_at"]) == scanned_at


def test_an_owner_does_not_see_entries_from_before_their_relation_began(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    issued = w.issue().json()
    assert w.scan(issued["token"]).status_code == 200
    clock.advance(timedelta(hours=1))
    w.owner = w.login(OWNER)
    with session_factory.begin() as session:  # the relation now began after the entry
        set_community_context(session, w.b.community)
        session.execute(
            text("UPDATE residents.person_unit SET valid_from = :at WHERE kind = 'owner'"),
            {"at": clock.now()},
        )

    listed = client.get(f"{w.base}/units/{w.b.unit}/visitor-qrs", headers=w.owner).json()

    assert [item["entered_at"] for item in listed] == [None]


def test_a_manager_without_the_gate_permission_does_not_see_entries(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    from tests.residents.integration.support import GRANTOR, member, roles

    from mi_conjunto.residents.domain.permissions import Permission
    from mi_conjunto.residents.domain.roles import ADMINISTRATOR

    w = world(client, session_factory, open_account, auth_headers, clock)
    issued = w.issue().json()
    assert w.scan(issued["token"]).status_code == 200
    _, manager = member(session_factory, open_account, clock, w.b.community, "mgr@example.com")
    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        use = roles(session, clock)
        role = use.create_role(w.b.community, GRANTOR, "Gestor", [Permission.UNITS_MANAGE])
        use.assign(w.b.community, GRANTOR, manager, role.id, None)

    listed = client.get(
        f"{w.base}/units/{w.b.unit}/visitor-qrs", headers=auth_headers("mgr@example.com")
    )

    assert listed.status_code == 200
    assert [item["entered_at"] for item in listed.json()] == [None]
    # An administrator holds `units.manage` and `gatehouse.operate`: the instant is theirs too.
    _, boss = member(session_factory, open_account, clock, w.b.community, "boss@example.com")
    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        use = roles(session, clock)
        admin = use.seed_system_roles(w.b.community)[ADMINISTRATOR]
        use.assign(w.b.community, GRANTOR, boss, admin.id, None)
    seen = client.get(
        f"{w.base}/units/{w.b.unit}/visitor-qrs", headers=auth_headers("boss@example.com")
    ).json()
    assert seen[0]["entered_at"] is not None


def test_the_same_code_can_be_shown_again_from_the_list(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    token = w.issue().json()["token"]

    listed = client.get(f"{w.base}/units/{w.b.unit}/visitor-qrs", headers=w.owner)

    assert listed.status_code == 200
    assert [item["token"] for item in listed.json()] == [token]


def test_a_household_member_cannot_issue_list_or_void(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    issued = w.issue().json()

    assert w.issue(headers=w.household).status_code == 403
    assert (
        client.get(f"{w.base}/units/{w.b.unit}/visitor-qrs", headers=w.household).status_code == 403
    )
    assert w.void(issued["id"], headers=w.household).status_code == 403


def test_a_guard_who_is_not_a_resident_cannot_issue_and_a_resident_cannot_scan(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    token = w.issue().json()["token"]

    assert w.issue(headers=w.guard).status_code == 403
    scanned = client.post(
        f"{w.base}/gate/entries", json={"gate_id": w.gate, "token": token}, headers=w.owner
    )
    assert scanned.status_code == 403


def test_the_day_is_today_or_up_to_seven_days_ahead(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)

    assert w.issue(ahead=-1).status_code == 422
    assert w.issue(ahead=8).status_code == 422
    assert w.issue(ahead=7).status_code == 201
    assert w.issue(name="  ").status_code == 422


def test_a_code_is_refused_before_its_day_and_after_it(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    token = w.issue(ahead=1).json()["token"]

    early = w.scan(token)
    assert (early.status_code, early.json()["detail"]) == (409, {"reason": "not_yet"})
    w.next_day()
    assert w.scan(token).status_code == 200  # the whole day counts
    other = w.issue(name="Late", ahead=0).json()["token"]
    w.next_day()
    late = w.scan(other)
    assert (late.status_code, late.json()["detail"]) == (409, {"reason": "expired"})


def test_a_void_code_is_refused_and_voiding_twice_answers_the_same(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    issued = w.issue().json()

    assert w.void(issued["id"]).json()["status"] == "void"
    assert w.void(issued["id"]).status_code == 200
    refused = w.scan(issued["token"])
    assert (refused.status_code, refused.json()["detail"]) == (409, {"reason": "void"})
    assert w.void(str(uuid4())).status_code == 404


def test_the_unit_cannot_hold_more_active_codes_than_its_cap(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)

    results = [w.issue(name=f"V{n}").status_code for n in range(11)]

    assert results == [201] * 10 + [409]
    voided = client.get(f"{w.base}/units/{w.b.unit}/visitor-qrs", headers=w.owner).json()[0]
    w.void(voided["id"])
    assert w.issue().status_code == 201  # a void code frees its place


def test_a_forged_unknown_or_foreign_token_and_an_unknown_gate_are_404(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    token = w.issue().json()["token"]

    assert w.scan("not-a-token").status_code == 404
    assert w.scan(token[:-2] + ("AA" if token[-2:] != "AA" else "BB")).status_code == 404
    assert w.scan(token, gate=str(uuid4())).status_code == 404
    assert w.scan(token).status_code == 200  # the failures spent nothing


def test_another_communitys_guard_cannot_use_a_code_and_gates_are_not_shared(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    token = w.issue().json()["token"]
    other = build(session_factory, open_account, clock, nit="900654321-0", tag="2")
    guard_b = auth_headers(GUARD_EMAIL.replace("@", "2@"))
    base_b = f"/communities/{other.community}"
    gate_b = client.post(f"{base_b}/gates", json={"name": "Main"}, headers=guard_b)
    assert gate_b.status_code == 201  # the same name in another community is fine

    scanned = client.post(
        f"{base_b}/gate/entries",
        json={"gate_id": gate_b.json()["id"], "token": token},
        headers=guard_b,
    )
    assert scanned.status_code == 404
    assert client.get(f"{base_b}/gates", headers=guard_b).json() == [gate_b.json()]
    assert w.scan(token).status_code == 200


def test_gate_names_are_unique_per_community(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)

    again = client.post(f"{w.base}/gates", json={"name": "Main"}, headers=w.guard)

    assert again.status_code == 409
    assert client.post(f"{w.base}/gates", json={"name": " "}, headers=w.guard).status_code == 422
    assert client.post(f"{w.base}/gates", json={"name": "X"}, headers=w.owner).status_code == 403
    assert [g["name"] for g in client.get(f"{w.base}/gates", headers=w.guard).json()] == ["Main"]


def test_the_application_role_cannot_delete_or_rewrite_what_must_stay(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    import pytest
    from sqlalchemy.exc import ProgrammingError

    w = world(client, session_factory, open_account, auth_headers, clock)
    w.scan(w.issue().json()["token"])
    statements = [
        "DELETE FROM gatehouse.visit_qr",
        "UPDATE gatehouse.visit_qr SET valid_on = valid_on + 1",
        "DELETE FROM gatehouse.qr_entry",
        "UPDATE gatehouse.qr_entry SET gate_id = gate_id",
        "DELETE FROM gatehouse.visitor",
        "DELETE FROM gatehouse.gate",
        "UPDATE gatehouse.gate SET name = 'x'",
    ]
    for statement in statements:
        with session_factory() as session, pytest.raises(ProgrammingError):
            set_community_context(session, w.b.community)
            session.execute(text(statement))


def test_staff_who_are_not_residents_list_the_codes_without_the_working_token(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    from tests.residents.integration.support import GRANTOR, roles

    from mi_conjunto.residents.domain.roles import ADMINISTRATOR

    w = world(client, session_factory, open_account, auth_headers, clock)
    issued = w.issue().json()
    # The guard has no `units.manage`: give a second account the administrator role.
    from tests.residents.integration.support import member

    _, boss = member(session_factory, open_account, clock, w.b.community, "boss@example.com")
    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        use = roles(session, clock)
        role = use.seed_system_roles(w.b.community)[ADMINISTRATOR]
        use.assign(w.b.community, GRANTOR, boss, role.id, None)
    staff = auth_headers("boss@example.com")

    listed = client.get(f"{w.base}/units/{w.b.unit}/visitor-qrs", headers=staff)

    assert listed.status_code == 200
    assert [(item["id"], item["token"]) for item in listed.json()] == [(issued["id"], None)]
    voided = w.void(issued["id"], headers=staff)
    assert voided.status_code == 200 and voided.json()["token"] is None


def test_a_tenant_issues_and_loses_the_code_the_moment_the_tenancy_ends(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    from tests.residents.integration.support import ADMIN, member, people

    from mi_conjunto.shared.api import local_date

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
    tenant_headers = auth_headers("tenant@example.com")

    issued = w.issue(headers=tenant_headers)
    assert issued.status_code == 201, issued.text
    token = issued.json()["token"]
    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        people(session, clock).close(w.b.community, w.b.unit, tenancy.id, ADMIN)

    refused = w.scan(token)

    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        {"reason": "issuer_lost_access"},
    )


def test_validating_an_entry_answers_in_under_300_ms_at_the_95th_percentile(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    import time
    from uuid import UUID, uuid4

    from mi_conjunto.gatehouse.adapters.postgres_repositories import PostgresQrRepository
    from mi_conjunto.gatehouse.domain.tokens import GatehouseKeys, QrTokens
    from mi_conjunto.gatehouse.domain.visit import QrId, QrStatus, VisitorId, VisitQr
    from mi_conjunto.shared.api import local_date

    w = world(client, session_factory, open_account, auth_headers, clock)
    tokens = QrTokens(GatehouseKeys.derive("g" * 40))
    scans = 60
    issued: list[str] = []
    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        repo = PostgresQrRepository(session)
        for _ in range(scans):  # straight into the table: the unit's cap is not under test here
            qr = VisitQr(
                id=QrId(uuid4()),
                community_id=w.b.community,
                unit_id=w.b.unit,
                visitor_id=VisitorId(uuid4()),
                issued_by=UUID(str(w.b.owner)),
                valid_on=local_date(clock.now()),
                status=QrStatus.ACTIVE,
                issued_at=clock.now(),
            )
            repo.add(qr, "Visitor", None)
            issued.append(tokens.issue(w.b.community, qr.id))

    durations: list[float] = []
    for token in issued:
        started = time.perf_counter()
        answer = w.scan(token)
        durations.append(time.perf_counter() - started)
        assert answer.status_code == 200, answer.text

    durations.sort()
    assert durations[int(len(durations) * 0.95) - 1] < 0.3
