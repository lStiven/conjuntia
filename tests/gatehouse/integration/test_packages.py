"""Packages against PostgreSQL (M10.4): registering, the notification queued in the same
transaction, the log event, delivering once, who reads, isolation and the grants."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker
from tests.gatehouse.integration.support import GUARD_EMAIL, build
from tests.gatehouse.integration.test_visitor_qrs import Login, World, world

from mi_conjunto.gatehouse.adapters.postgres_repositories import PostgresPackageRepository
from mi_conjunto.gatehouse.domain.visit import PackageId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock


def receive(w: World, description: str = "Caja de Rappi", unit: Any = None) -> Any:
    return w.client.post(
        f"{w.base}/gate/packages",
        json={"gate_id": w.gate, "unit_id": str(unit or w.b.unit), "description": description},
        headers=w.guard,
    )


def deliver(w: World, package_id: str, person: Any = None, headers: Any = None) -> Any:
    return w.client.post(
        f"{w.base}/gate/packages/{package_id}/deliver",
        json={"person_id": str(person or w.b.household)},
        headers=headers or w.guard,
    )


def count(session_factory: sessionmaker[Session], w: World, sql: str) -> int:
    with session_factory() as session:
        set_community_context(session, w.b.community)
        return int(session.scalar(text(sql)) or 0)


def test_registering_a_package_queues_the_notice_and_logs_it_in_the_same_transaction(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)

    made = receive(w)

    assert made.status_code == 201, made.text
    assert made.json()["description"] == "Caja de Rappi"
    assert made.json()["delivered_at"] is None
    emails = "SELECT count(*) FROM shared.job WHERE kind = 'notifications.send_email'"
    assert count(session_factory, w, emails) == 1  # the owner; the household member is not told
    told = "SELECT payload->>'person_id' FROM shared.job WHERE kind = 'notifications.send_email'"
    with session_factory() as session:
        set_community_context(session, w.b.community)
        assert session.scalar(text(told)) == str(w.b.owner)
    events = "SELECT count(*) FROM gatehouse.gate_event WHERE kind = 'package' AND via = 'package'"
    assert count(session_factory, w, events) == 1
    assert count(session_factory, w, "SELECT count(*) FROM gatehouse.package") == 1


def test_a_refused_package_queues_nothing(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)

    assert receive(w, description="  ").status_code == 422
    assert receive(w, description="x" * 101).status_code == 422
    assert receive(w, description="Caja\u0007").status_code == 422
    assert receive(w, description="Caja\u0000").status_code == 422
    assert receive(w, unit=uuid4()).status_code == 404
    bad_gate = client.post(
        f"{w.base}/gate/packages",
        json={"gate_id": str(uuid4()), "unit_id": str(w.b.unit), "description": "Caja"},
        headers=w.guard,
    )
    assert bad_gate.status_code == 404
    for table in ("gatehouse.package", "gatehouse.gate_event", "shared.job"):
        sql = f"SELECT count(*) FROM {table}"
        if table == "shared.job":
            sql += " WHERE kind = 'notifications.send_email'"
        assert count(session_factory, w, sql) == 0


def test_a_package_is_delivered_to_a_person_of_the_unit_once(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    package = receive(w).json()

    first = deliver(w, package["id"])
    second = deliver(w, package["id"], person=w.b.owner)

    assert first.status_code == 200, first.text
    assert first.json()["delivered_to"] == str(w.b.household)
    assert first.json()["delivered_at"] is not None
    assert second.status_code == 409
    pending = client.get(f"{w.base}/gate/packages", headers=w.guard).json()
    assert pending == []


def test_only_a_person_of_the_unit_takes_it_and_an_unknown_package_is_404(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    other = build(session_factory, open_account, clock, nit="900654321-0", tag="2")
    package = receive(w).json()

    assert deliver(w, package["id"], person=other.owner).status_code == 422
    assert deliver(w, str(uuid4())).status_code == 404
    assert deliver(w, package["id"], headers=w.owner).status_code == 403  # staff only
    assert deliver(w, package["id"]).status_code == 200  # nothing above spent it


def test_who_reads_a_units_packages(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    receive(w, "Primero")
    clock.advance(timedelta(minutes=1))
    receive(w, "Segundo")
    url = f"{w.base}/units/{w.b.unit}/packages"

    for headers in (w.owner, w.household, w.guard):  # a resident of the unit, and the staff
        assert [p["description"] for p in client.get(url, headers=headers).json()] == [
            "Segundo",
            "Primero",
        ]
    other = build(session_factory, open_account, clock, nit="900654321-0", tag="2")
    stranger = auth_headers(GUARD_EMAIL.replace("@", "2@"))
    assert client.get(f"{w.base}/units/{other.unit}/packages", headers=w.owner).status_code == 403
    assert client.get(f"{w.base}/units/{w.b.unit}/packages", headers=stranger).status_code in (
        403,
        404,
    )
    pending = client.get(f"{w.base}/gate/packages", headers=w.guard).json()
    assert [p["description"] for p in pending] == ["Primero", "Segundo"]  # oldest first
    assert client.get(f"{w.base}/gate/packages", headers=w.owner).status_code == 403


def test_another_communitys_packages_are_never_visible(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    package = receive(w).json()
    other = build(session_factory, open_account, clock, nit="900654321-0", tag="2")
    guard_b = auth_headers(GUARD_EMAIL.replace("@", "2@"))
    base_b = f"/communities/{other.community}"

    # Its own community's guard sees none of ours, by either list.
    assert client.get(f"{base_b}/gate/packages", headers=guard_b).json() == []
    ours = client.get(f"{base_b}/units/{w.b.unit}/packages", headers=guard_b)
    assert ours.status_code == 404  # our unit is not theirs: like one that does not exist
    assert ours.json() == client.get(f"{base_b}/units/{uuid4()}/packages", headers=guard_b).json()
    assert client.get(f"{base_b}/units/{other.unit}/packages", headers=guard_b).json() == []
    # And cannot hand ours over: it is just missing there.
    delivered = client.post(
        f"{base_b}/gate/packages/{package['id']}/deliver",
        json={"person_id": str(other.owner)},
        headers=guard_b,
    )
    assert delivered.status_code == 404
    # Ours is still waiting at its own gate.
    assert [p["id"] for p in client.get(f"{w.base}/gate/packages", headers=w.guard).json()] == [
        package["id"]
    ]
    # A guard of one community cannot read another's list at all.
    assert client.get(f"{w.base}/gate/packages", headers=guard_b).status_code in (403, 404)


def test_the_application_role_cannot_delete_or_rewrite_a_package(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    receive(w)
    for statement in (
        "DELETE FROM gatehouse.package",
        "UPDATE gatehouse.package SET description = 'x'",
        "UPDATE gatehouse.package SET unit_id = unit_id",
    ):
        with session_factory() as session, pytest.raises(ProgrammingError):
            set_community_context(session, w.b.community)
            session.execute(text(statement))
    # The delivery's own columns are allowed, but never half of them.
    with session_factory() as session, pytest.raises(IntegrityError):
        set_community_context(session, w.b.community)
        session.execute(text("UPDATE gatehouse.package SET delivered_at = received_at"))


def test_two_deliveries_of_one_package_at_once_have_one_winner(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    package = PackageId(UUID(receive(w).json()["id"]))
    competitors = 4
    start = Barrier(competitors)

    def take(n: int) -> bool:
        with session_factory() as session:
            set_community_context(session, w.b.community)
            repo = PostgresPackageRepository(session)
            start.wait()
            won = repo.deliver(w.b.community, package, uuid4(), uuid4(), clock.now())
            session.commit()
            return won

    with ThreadPoolExecutor(max_workers=competitors) as pool:
        outcomes = sorted(pool.map(take, range(competitors)))

    assert outcomes == [False] * (competitors - 1) + [True]
    delivered = "SELECT count(*) FROM gatehouse.package WHERE delivered_at IS NOT NULL"
    assert count(session_factory, w, delivered) == 1
