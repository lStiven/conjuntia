"""M10.5 against PostgreSQL: what an owner or a tenant issued is voided when they leave the
unit, and a visitor is erased on request without editing the gate log."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.gatehouse.integration.support import GUARD_EMAIL, build, day
from tests.gatehouse.integration.test_temporary_passes import issue_pass
from tests.gatehouse.integration.test_visitor_qrs import Login, World, world
from tests.residents.integration.support import ADMIN, GRANTOR, member, people, roles

from mi_conjunto.communities.api import UnitId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.api import PersonId, TenancyEnded
from mi_conjunto.residents.domain.relations import RelationId
from mi_conjunto.residents.domain.roles import ADMINISTRATOR
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock, local_date


def states(session_factory: sessionmaker[Session], w: World) -> dict[str, list[tuple[str, Any]]]:
    with session_factory() as session:
        set_community_context(session, w.b.community)
        out: dict[str, list[tuple[str, Any]]] = {}
        for table in ("visit_qr", "temporary_pass"):
            rows = session.execute(
                text(f"SELECT status, void_reason FROM gatehouse.{table} ORDER BY issued_at")
            ).all()
            out[table] = [(r.status, r.void_reason) for r in rows]
        return out


def owner_relation(session_factory: sessionmaker[Session], w: World) -> UUID:
    with session_factory() as session:
        set_community_context(session, w.b.community)
        found = session.scalar(
            text("SELECT id FROM residents.person_unit WHERE person_id = :p AND kind = 'owner'"),
            {"p": w.b.owner},
        )
    assert found is not None
    return UUID(str(found))


def test_removing_an_owner_voids_the_codes_and_passes_they_issued_in_that_unit(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    assert w.issue().status_code == 201
    assert issue_pass(w).status_code == 201
    relation = owner_relation(session_factory, w)

    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        events = client.app.state.events.publisher(session)  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
        people(session, clock, events=events).close(
            w.b.community, w.b.unit, RelationId(relation), ADMIN
        )

    voided = states(session_factory, w)
    assert [s for s, _ in voided["visit_qr"]] == ["void"]
    assert [s for s, _ in voided["temporary_pass"]] == ["void"]
    assert voided["visit_qr"][0][1] == "voided: the owner who issued it was removed"


def test_a_tenancy_that_ended_voids_only_what_that_person_issued(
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
    tenant_headers = auth_headers("tenant@example.com")
    assert w.issue(headers=tenant_headers).status_code == 201
    assert issue_pass(w, headers=tenant_headers).status_code == 201
    assert w.issue().status_code == 201  # the owner's own code

    def end_tenancy(unit: Any) -> None:
        with session_factory.begin() as session:
            set_community_context(session, w.b.community)
            client.app.state.events.publisher(session).publish(  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
                TenancyEnded(w.b.community, unit, PersonId(tenant), clock.now())
            )

    end_tenancy(UnitId(uuid4()))  # another unit: what they issued here is untouched
    untouched = states(session_factory, w)
    assert [s for s, _ in untouched["visit_qr"]] == ["active", "active"]
    assert [s for s, _ in untouched["temporary_pass"]] == ["active"]

    # The person still holds a tenancy here (a renewed lease, a tenant who bought the unit): what
    # they issued stays valid even if an event for an earlier relation arrives (2026-12-09).
    end_tenancy(w.b.unit)
    assert states(session_factory, w) == untouched

    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        tenancy = session.scalar(
            text("SELECT id FROM residents.person_unit WHERE person_id = :p AND kind = 'tenant'"),
            {"p": tenant},
        )
        people(session, clock).close(w.b.community, w.b.unit, RelationId(tenancy), ADMIN)

    end_tenancy(w.b.unit)
    voided = states(session_factory, w)
    assert sorted(s for s, _ in voided["visit_qr"]) == ["active", "void"]  # the owner's stays
    assert [s for s, _ in voided["temporary_pass"]] == ["void"]
    assert "voided: the issuer's tenancy ended" in [r for _, r in voided["visit_qr"]]


def staff(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    w: World,
) -> dict[str, str]:
    _, boss = member(session_factory, open_account, clock, w.b.community, "boss@example.com")
    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        use = roles(session, clock)
        role = use.seed_system_roles(w.b.community)[ADMINISTRATOR]
        use.assign(w.b.community, GRANTOR, boss, role.id, None)
    return auth_headers("boss@example.com")


def test_erasing_a_visitor_clears_their_data_voids_their_codes_and_leaves_the_log(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    admin = staff(session_factory, open_account, auth_headers, clock, w)
    issued = w.issue(name="Ana Gil").json()
    assert w.scan(issued["token"], document="1020304050").status_code == 200
    other_code = w.issue(name="Otro").json()  # another visitor: must stay untouched
    with session_factory() as session:
        set_community_context(session, w.b.community)
        before = session.execute(
            text("SELECT id, visitor_ref, document_hmac FROM gatehouse.gate_event")
        ).one()
        stored = session.scalar(
            text("SELECT visitor_id FROM gatehouse.visit_qr WHERE id = :i"), {"i": issued["id"]}
        )
    # The administration learns the id from the API, never from the database.
    visitor_id = issued["visitor_id"]
    assert visitor_id == str(stored)

    first = client.post(f"{w.base}/visitors/{visitor_id}/erase", headers=admin)
    clock.advance(timedelta(minutes=5))
    again = client.post(f"{w.base}/visitors/{visitor_id}/erase", headers=admin)

    assert first.status_code == 200, first.text
    assert again.json() == first.json()  # idempotent: the first instant
    with session_factory() as session:
        set_community_context(session, w.b.community)
        row = session.execute(
            text(
                "SELECT name, document, document_hmac, erased_at FROM gatehouse.visitor "
                "WHERE id = :i"
            ),
            {"i": visitor_id},
        ).one()
        after = session.execute(
            text("SELECT id, visitor_ref, document_hmac FROM gatehouse.gate_event")
        ).one()
    assert (row.name, row.document, row.document_hmac) == (None, None, None)
    assert row.erased_at is not None
    assert after == before  # the log keeps its opaque reference and is not edited
    listed = client.get(f"{w.base}/units/{w.b.unit}/visitor-qrs", headers=w.owner).json()
    by_id = {item["id"]: item for item in listed}
    assert by_id[issued["id"]]["visitor_name"] is None
    assert by_id[issued["id"]]["status"] == "void"
    assert by_id[other_code["id"]]["status"] == "active"
    assert by_id[other_code["id"]]["visitor_name"] == "Otro"


def test_erasing_also_voids_a_visitors_pass(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    admin = staff(session_factory, open_account, auth_headers, clock, w)
    issued = issue_pass(w).json()
    token, visitor_id = issued["token"], issued["visitor_id"]
    with session_factory() as session:
        set_community_context(session, w.b.community)
        stored = session.scalar(text("SELECT visitor_id FROM gatehouse.temporary_pass"))
    assert visitor_id == str(stored)  # the id the API answers is the one stored

    assert client.post(f"{w.base}/visitors/{visitor_id}/erase", headers=admin).status_code == 200

    refused = w.scan(token)
    assert (refused.status_code, refused.json()["detail"]) == (409, {"reason": "void"})


def test_only_staff_with_units_manage_erase_and_nobody_reaches_another_community(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    admin = staff(session_factory, open_account, auth_headers, clock, w)
    visitor_id = w.issue().json()["visitor_id"]
    url = f"{w.base}/visitors/{visitor_id}/erase"
    other = build(session_factory, open_account, clock, nit="900654321-0", tag="2")
    guard_b = auth_headers(GUARD_EMAIL.replace("@", "2@"))

    assert client.post(url, headers=w.owner).status_code == 403
    assert client.post(url, headers=w.guard).status_code == 403
    assert client.post(url, headers=guard_b).status_code in (403, 404)
    assert client.post(f"{w.base}/visitors/{uuid4()}/erase", headers=admin).status_code == 404
    other_url = f"/communities/{other.community}/visitors/{visitor_id}/erase"
    other_admin = staff_for(session_factory, open_account, auth_headers, clock, other)
    assert client.post(other_url, headers=other_admin).status_code == 404
    with session_factory() as session:
        set_community_context(session, w.b.community)
        name = session.scalar(text("SELECT name FROM gatehouse.visitor"))
    assert name is not None  # the other community's request changed nothing


def staff_for(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    building: Any,
) -> dict[str, str]:
    _, boss = member(session_factory, open_account, clock, building.community, "boss2@example.com")
    with session_factory.begin() as session:
        set_community_context(session, building.community)
        use = roles(session, clock)
        role = use.seed_system_roles(building.community)[ADMINISTRATOR]
        use.assign(building.community, GRANTOR, boss, role.id, None)
    return auth_headers("boss2@example.com")


def test_a_visitor_let_in_by_intercom_is_found_by_document_and_erased_through_the_api(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Login,
    clock: ManualClock,
    gate_log: object,
    ship_log: Callable[[], None],
) -> None:
    w = world(client, session_factory, open_account, auth_headers, clock)
    admin = staff(session_factory, open_account, auth_headers, clock, w)
    entered = client.post(
        f"{w.base}/gate/entries",
        json={
            "gate_id": w.gate,
            "unit_id": str(w.b.unit),
            "visitor_name": "Ana Gil",
            "document": "AB1234",
            "authorised_by": str(w.b.owner),
        },
        headers=w.guard,
    )
    assert entered.status_code == 200, entered.text
    ship_log()

    found = client.post(
        f"{w.base}/gate/movements/by-document", json={"document": "AB1234"}, headers=admin
    ).json()
    at_gate = client.get(
        f"{w.base}/gates/{w.gate}/movements", params={"day": day(clock)}, headers=w.guard
    ).json()
    residents_answer = client.get(f"{w.base}/units/{w.b.unit}/movements", headers=w.owner)
    assert residents_answer.status_code == 200, residents_answer.text
    residents_view = residents_answer.json()
    assert residents_view, "the owner sees the entry, so the check below looks at something"
    [visitor_id] = {m["visitor_ref"] for m in found}
    erased = client.post(f"{w.base}/visitors/{visitor_id}/erase", headers=admin)

    assert [m["visitor_ref"] for m in at_gate] == [visitor_id]
    assert all("visitor_ref" not in m for m in residents_view)  # staff-only
    assert erased.status_code == 200, erased.text
    with session_factory() as session:
        set_community_context(session, w.b.community)
        left = session.execute(
            text("SELECT name, document FROM gatehouse.visitor WHERE id = :v"), {"v": visitor_id}
        ).one()
    assert tuple(left) == (None, None)
