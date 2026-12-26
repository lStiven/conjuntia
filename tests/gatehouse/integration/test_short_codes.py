"""The short code typed at the gate, over HTTP against PostgreSQL: the way in and out, who sees
it, the unit and the community it is confined to, and the limit of wrong ones."""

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
from tests.gatehouse.integration.support import GUARD_EMAIL, build
from tests.gatehouse.integration.test_temporary_passes import issue_pass
from tests.gatehouse.integration.test_visitor_qrs import World, world
from tests.residents.integration.support import GRANTOR, member, new_unit, roles

from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock


@pytest.fixture
def w(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> World:
    return world(client, session_factory, open_account, auth_headers, clock)


def typed(w: World, way: str, code: str, **over: Any) -> Any:
    headers = over.pop("headers", w.guard)
    body = {"gate_id": w.gate, "unit_id": str(w.b.unit), "short_code": code, **over}
    return w.client.post(f"{w.base}/gate/{way}", json=body, headers=headers)


def other_than(*codes: str) -> str:
    """Six digits that none of these codes has."""
    return next(c for c in (f"{n:06d}" for n in range(10)) if c not in codes)


def failures(session_factory: sessionmaker[Session], w: World) -> int:
    with session_factory() as session:
        set_community_context(session, w.b.community)
        return session.scalar(text("SELECT count(*) FROM gatehouse.short_code_failure")) or 0


def test_a_one_day_code_typed_by_hand_lets_one_person_in_once_and_out(
    w: World, session_factory: sessionmaker[Session]
) -> None:
    code = w.issue().json()["short_code"]
    assert len(code) == 6 and code.isdigit()

    early = typed(w, "exits", code)
    assert (early.status_code, early.json()["detail"]) == (409, {"reason": "not_inside"})
    entry = typed(w, "entries", code, document="1020304050")
    assert entry.status_code == 200, entry.text
    assert entry.json() == {"tower": "A", "number": "101", "visitor_name": "Juan Pérez"}
    again = typed(w, "entries", code)
    assert (again.status_code, again.json()["detail"]) == (409, {"reason": "used"})
    left = typed(w, "exits", code)
    assert (left.status_code, left.json()) == (200, {"tower": "A", "number": "101"})

    with session_factory() as session:
        set_community_context(session, w.b.community)
        logged = session.execute(
            text("SELECT kind, via FROM gatehouse.gate_event ORDER BY kind")
        ).all()
    assert [tuple(row) for row in logged] == [("entry", "qr"), ("exit", "qr")]
    assert failures(session_factory, w) == 0  # a refusal of a real code is not a wrong code


def test_a_pass_typed_by_hand_comes_and_goes(w: World) -> None:
    code = issue_pass(w).json()["short_code"]

    ways = [typed(w, way, code).status_code for way in ("entries", "exits", "entries")]

    assert ways == [200, 200, 200]


def test_a_void_code_is_refused_on_the_way_in_and_still_lets_its_visitor_out(w: World) -> None:
    issued = w.issue().json()
    assert typed(w, "entries", issued["short_code"]).status_code == 200
    voided = w.void(issued["id"]).json()
    assert voided["short_code"] == issued["short_code"]

    entry = typed(w, "entries", issued["short_code"])

    assert (entry.status_code, entry.json()["detail"]) == (409, {"reason": "void"})
    assert typed(w, "exits", issued["short_code"]).status_code == 200


def test_the_owner_reads_the_same_short_code_in_the_lists_and_the_staff_never_does(
    w: World,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
) -> None:
    codes = {"visitor-qrs": w.issue().json(), "passes": issue_pass(w).json()}
    _, manager = member(session_factory, open_account, w.clock, w.b.community, "mgr@example.com")
    with session_factory.begin() as session:
        set_community_context(session, w.b.community)
        use = roles(session, w.clock)
        role = use.create_role(w.b.community, GRANTOR, "Gestor", [Permission.UNITS_MANAGE])
        use.assign(w.b.community, GRANTOR, manager, role.id, None)
    staff = w.login("mgr@example.com")

    for kind, issued in codes.items():
        url = f"{w.base}/units/{w.b.unit}/{kind}"
        assert [c["short_code"] for c in w.client.get(url, headers=w.owner).json()] == [
            issued["short_code"]
        ]
        assert [c["short_code"] for c in w.client.get(url, headers=staff).json()] == [None]
        voided = w.client.post(f"{url}/{issued['id']}/void", headers=staff).json()
        assert (voided["token"], voided["short_code"]) == (None, None)


@pytest.mark.parametrize("way", ["entries", "exits"])
def test_only_the_gate_staff_types_codes(w: World, way: str) -> None:
    code = w.issue().json()["short_code"]

    assert typed(w, way, code, headers={}).status_code == 401
    assert typed(w, way, code, headers=w.owner).status_code == 403


@pytest.mark.parametrize("way", ["entries", "exits"])
def test_a_code_serves_only_with_its_unit(
    w: World, session_factory: sessionmaker[Session], way: str
) -> None:
    code = w.issue().json()["short_code"]
    neighbour = new_unit(session_factory, w.b.community, "102")

    wrong_unit = typed(w, way, code, unit_id=str(neighbour))
    no_unit = typed(w, way, code, unit_id=str(uuid4()))
    no_gate = typed(w, way, code, gate_id=str(uuid4()))

    assert (wrong_unit.status_code, wrong_unit.json()["detail"]) == (404, "Code not found")
    assert (no_unit.status_code, no_unit.json()["detail"]) == (404, "Unit not found")
    assert (no_gate.status_code, no_gate.json()["detail"]) == (404, "Gate not found")
    assert failures(session_factory, w) == 1  # only the code that matched nothing


@pytest.mark.parametrize("way", ["entries", "exits"])
def test_another_community_never_recognises_the_code_nor_counts_its_failures(
    w: World,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    way: str,
) -> None:
    code = w.issue().json()["short_code"]
    other = build(session_factory, open_account, w.clock, nit="900654321-0", number="101", tag="-b")
    theirs = World.__new__(World)
    theirs.client, theirs.b, theirs.base = w.client, other, f"/communities/{other.community}"
    theirs.guard = w.login(GUARD_EMAIL.replace("@", "-b@"))
    theirs.gate = w.client.post(
        f"{theirs.base}/gates", json={"name": "Main"}, headers=theirs.guard
    ).json()["id"]

    # Our unit named from their gate, our code against their unit, and their guard at our gate.
    foreign_unit = typed(theirs, way, code, unit_id=str(w.b.unit))
    foreign_code = typed(theirs, way, code)
    foreign_guard = typed(w, way, code, headers=theirs.guard)

    assert (foreign_unit.status_code, foreign_unit.json()["detail"]) == (404, "Unit not found")
    assert (foreign_code.status_code, foreign_code.json()["detail"]) == (404, "Code not found")
    assert foreign_guard.status_code == 404
    assert failures(session_factory, theirs) == 1
    assert failures(session_factory, w) == 0


def test_after_five_wrong_codes_the_unit_waits_and_the_qr_still_works(
    w: World, session_factory: sessionmaker[Session]
) -> None:
    issued = w.issue().json()
    wrong = other_than(issued["short_code"])
    answers = [typed(w, way, wrong).status_code for way in ("entries", "exits") * 3]
    assert answers == [404] * 5 + [429]

    for way in ("entries", "exits"):
        blocked = typed(w, way, issued["short_code"])
        assert blocked.status_code == 429
        assert blocked.headers["Retry-After"] == "900"
    assert failures(session_factory, w) == 5
    assert w.scan(issued["token"]).status_code == 200

    w.clock.advance(timedelta(minutes=15, seconds=1))
    w.guard = w.login(GUARD_EMAIL)
    assert typed(w, "exits", issued["short_code"]).status_code == 200


@pytest.mark.parametrize("way", ["entries", "exits"])
@pytest.mark.parametrize(
    "over",
    [
        {"short_code": "12345"},
        {"short_code": "1234567"},
        {"short_code": "12345a"},
        {"short_code": "١٢٣٤٥٦"},  # digits, but not the ones of a keypad
        {"unit_id": None},
        {"token": "abc"},
        {"person_id": str(uuid4())},
        {"document": "1"},
    ],
)
def test_a_malformed_request_is_refused_without_echoing_the_code(
    w: World, session_factory: sessionmaker[Session], way: str, over: dict[str, Any]
) -> None:
    code = over.get("short_code", "482913")

    refused = typed(w, way, code, **{k: v for k, v in over.items() if k != "short_code"})

    assert refused.status_code == 422
    assert code not in refused.text
    assert failures(session_factory, w) == 0


def test_a_document_that_breaks_the_rule_does_not_spend_the_code(w: World) -> None:
    code = w.issue().json()["short_code"]

    refused = typed(w, "entries", code, document="12.345")

    assert refused.status_code == 422
    assert typed(w, "entries", code, document="12345").status_code == 200


def test_the_failures_are_insert_only_for_the_application(
    w: World, session_factory: sessionmaker[Session]
) -> None:
    assert typed(w, "entries", "000000").status_code == 404
    for statement in (
        "DELETE FROM gatehouse.short_code_failure",
        "UPDATE gatehouse.short_code_failure SET failed_at = now()",
    ):
        with session_factory() as session:
            set_community_context(session, w.b.community)
            with pytest.raises(ProgrammingError, match="permission denied"):
                session.execute(text(statement))
