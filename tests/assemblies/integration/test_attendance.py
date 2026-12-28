"""Attendance against PostgreSQL (M11.2): the rotating code, the manual entry, one entry per
unit, the entry limit and who may do what."""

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
from tests.assemblies.integration.refusals import refusal
from tests.assemblies.integration.test_convene import Headers, community_with_admin, convene
from tests.assemblies.integration.test_opening import open_it, opened_ready, rows, units
from tests.residents.integration.support import ADMIN, member, new_unit, people

from mi_conjunto.assemblies.adapters.postgres_repositories import (
    CopiedUnits,
    PostgresAssemblyRepository,
    PostgresAttendanceRepository,
    PostgresProxyRepository,
    ResidentsOwners,
)
from mi_conjunto.assemblies.application.attendance import Attendances
from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

World = tuple[CommunityId, dict[str, str], str, list[UUID]]


def open_world(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
    rules: dict[str, Any] | None = None,
) -> World:
    """An open assembly of four units owned by o0..o3@example.com, and its administrator."""
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ids = units(session_factory, open_account, clock, community)
    if rules:
        assert (
            client.patch(f"/communities/{community}/rules", json=rules, headers=admin).status_code
            == 200
        )
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)
    assert open_it(client, admin, community, assembly, 4).status_code == 200
    return community, admin, assembly, ids


def screen_code(
    client: TestClient, admin: dict[str, str], community: CommunityId, assembly: str
) -> str:
    shown = client.get(
        f"/communities/{community}/assemblies/{assembly}/attendance/code", headers=admin
    )
    assert shown.status_code == 200, shown.text
    return str(shown.json()["code"])


def scan(
    client: TestClient,
    who: dict[str, str],
    community: CommunityId,
    assembly: str,
    unit: UUID,
    code: str,
) -> Any:
    return client.post(
        f"/communities/{community}/assemblies/{assembly}/attendance",
        json={"unit_id": str(unit), "code": code},
        headers=who,
    )


def attendance_count(session_factory: sessionmaker[Session], community: CommunityId) -> int:
    return len(rows(session_factory, community, "SELECT 1 FROM assemblies.attendance"))


def test_an_owner_registers_their_unit_with_the_code_on_the_screen(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = open_world(
        client, session_factory, open_account, auth_headers, clock
    )
    owner = auth_headers("o0@example.com")

    done = scan(
        client, owner, community, assembly, ids[0], screen_code(client, admin, community, assembly)
    )

    assert done.status_code == 201, done.text
    assert done.json()["method"] == "qr"
    listed = client.get(
        f"/communities/{community}/assemblies/{assembly}/attendance", headers=admin
    ).json()
    assert [(entry["unit_id"], entry["method"]) for entry in listed] == [(str(ids[0]), "qr")]


def test_a_unit_counts_once_whoever_arrives_and_however_it_was_registered(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = open_world(
        client, session_factory, open_account, auth_headers, clock
    )
    # A second owner of the first unit.
    _, second = member(session_factory, open_account, clock, community, "second@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, UnitId(ids[0]), second, ADMIN)
    code = screen_code(client, admin, community, assembly)

    first = scan(client, auth_headers("o0@example.com"), community, assembly, ids[0], code)
    other = scan(client, auth_headers("second@example.com"), community, assembly, ids[0], code)
    repeat = scan(client, auth_headers("o0@example.com"), community, assembly, ids[0], code)
    manual = client.post(
        f"/communities/{community}/assemblies/{assembly}/attendance/manual",
        json={"unit_id": str(ids[0])},
        headers=admin,
    )

    assert first.status_code == 201
    assert other.status_code == repeat.status_code == manual.status_code == 200
    assert other.json() == repeat.json() == manual.json() == first.json()  # the first entry
    assert attendance_count(session_factory, community) == 1


def test_a_wrong_or_stale_code_is_refused_and_the_previous_window_still_works(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = open_world(
        client, session_factory, open_account, auth_headers, clock
    )
    code = screen_code(client, admin, community, assembly)
    owners = [auth_headers(f"o{i}@example.com") for i in range(3)]

    wrong = scan(client, owners[0], community, assembly, ids[0], "AAAAAAAAAAAAAAAA")
    clock.advance(timedelta(seconds=30))  # the screen moved on: still accepted
    recent = scan(client, owners[1], community, assembly, ids[1], code)
    clock.advance(timedelta(seconds=90))  # a photo kept this long is worthless
    stale = scan(client, owners[2], community, assembly, ids[2], code)

    accented = scan(client, owners[0], community, assembly, ids[0], "É")
    assert accented.status_code == 422  # rejected as input, not a 500
    assert wrong.status_code == 422
    assert recent.status_code == 201, recent.text
    assert stale.status_code == 422
    assert attendance_count(session_factory, community) == 1


def test_only_an_owner_of_the_unit_registers_it_with_the_code(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = open_world(
        client, session_factory, open_account, auth_headers, clock
    )
    code = screen_code(client, admin, community, assembly)

    others = scan(client, auth_headers("o1@example.com"), community, assembly, ids[0], code)
    admin_scan = scan(client, admin, community, assembly, ids[0], code)  # no unit, no scan
    unknown = scan(client, auth_headers("o0@example.com"), community, assembly, UUID(int=7), code)

    assert refusal(others) == refusal(admin_scan) == (403, "not_your_unit")
    assert refusal(unknown) == (403, "not_your_unit")  # not their unit, whatever it is
    assert attendance_count(session_factory, community) == 0


def test_the_manual_entry_and_the_screen_are_the_conveners_and_say_how_it_was_done(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = open_world(
        client, session_factory, open_account, auth_headers, clock
    )
    owner = auth_headers("o0@example.com")
    base = f"/communities/{community}/assemblies/{assembly}"

    by_owner = client.post(
        f"{base}/attendance/manual", json={"unit_id": str(ids[0])}, headers=owner
    )
    code_for_owner = client.get(f"{base}/attendance/code", headers=owner)
    list_for_owner = client.get(f"{base}/attendance", headers=owner)
    done = client.post(f"{base}/attendance/manual", json={"unit_id": str(ids[1])}, headers=admin)
    foreign_unit = client.post(
        f"{base}/attendance/manual", json={"unit_id": str(UUID(int=7))}, headers=admin
    )

    assert by_owner.status_code == code_for_owner.status_code == list_for_owner.status_code == 403
    assert done.status_code == 201, done.text
    assert done.json()["method"] == "manual"
    entry = rows(
        session_factory,
        community,
        "SELECT method, person_id, registered_by FROM assemblies.attendance",
    )[0]
    assert entry.method == "manual" and entry.person_id is None and entry.registered_by is not None
    assert foreign_unit.status_code == 404


def test_a_manual_entry_is_refused_for_a_unit_with_no_owner_in_force(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = open_world(
        client, session_factory, open_account, auth_headers, clock
    )
    with session_factory.begin() as session:  # the owner of the first unit left after opening
        set_community_context(session, community)
        session.execute(
            text(
                "UPDATE residents.person_unit SET valid_until = valid_from "
                "WHERE unit_id = :unit AND kind = 'owner'"
            ),
            {"unit": ids[0]},
        )
    base = f"/communities/{community}/assemblies/{assembly}"

    refused = client.post(f"{base}/attendance/manual", json={"unit_id": str(ids[0])}, headers=admin)
    allowed = client.post(f"{base}/attendance/manual", json={"unit_id": str(ids[1])}, headers=admin)

    assert refusal(refused) == (409, "unit_without_owner")
    assert allowed.status_code == 201
    assert attendance_count(session_factory, community) == 1


def test_attendance_needs_an_open_assembly(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ids = units(session_factory, open_account, clock, community)
    assembly = convene(client, admin, community, clock).json()["id"]  # convened, not open
    base = f"/communities/{community}/assemblies/{assembly}"

    code = client.get(f"{base}/attendance/code", headers=admin)
    manual = client.post(f"{base}/attendance/manual", json={"unit_id": str(ids[0])}, headers=admin)
    scanned = scan(client, auth_headers("o0@example.com"), community, assembly, ids[0], "X")

    assert refusal(code) == refusal(manual) == refusal(scanned) == (409, "assembly_not_open")
    assert attendance_count(session_factory, community) == 0


def test_the_communitys_entry_limit_closes_the_door_for_both_ways_to_register(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = open_world(
        client,
        session_factory,
        open_account,
        auth_headers,
        clock,
        {"assembly_entry_limit_minutes": 10},
    )
    code = screen_code(client, admin, community, assembly)
    on_time = scan(client, auth_headers("o0@example.com"), community, assembly, ids[0], code)
    clock.advance(timedelta(minutes=11))
    admin = auth_headers("admin@example.com")
    late_code = client.get(
        f"/communities/{community}/assemblies/{assembly}/attendance/code", headers=admin
    )
    late_manual = client.post(
        f"/communities/{community}/assemblies/{assembly}/attendance/manual",
        json={"unit_id": str(ids[1])},
        headers=admin,
    )

    assert on_time.status_code == 201
    late_scan = scan(client, auth_headers("o1@example.com"), community, assembly, ids[1], code)
    assert refusal(late_code) == refusal(late_manual) == (409, "entry_closed")
    assert refusal(late_scan) == (409, "entry_closed")
    assert attendance_count(session_factory, community) == 1


def test_a_limit_set_after_the_assembly_opened_does_not_apply_to_it(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = open_world(
        client, session_factory, open_account, auth_headers, clock
    )
    set_limit = client.patch(
        f"/communities/{community}/rules", json={"assembly_entry_limit_minutes": 1}, headers=admin
    )
    clock.advance(timedelta(minutes=30))
    admin = auth_headers("admin@example.com")

    manual = client.post(
        f"/communities/{community}/assemblies/{assembly}/attendance/manual",
        json={"unit_id": str(ids[0])},
        headers=admin,
    )

    assert set_limit.status_code == 200
    assert manual.status_code == 201, manual.text  # the rule copied at opening had no limit


def test_attendance_of_another_community_is_a_404(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, _ = open_world(
        client, session_factory, open_account, auth_headers, clock
    )
    other, other_admin = community_with_admin(
        session_factory, open_account, clock, auth_headers, "900123457-5", "other@example.com"
    )
    foreign_unit = new_unit(session_factory, other, "9")

    asked = client.get(
        f"/communities/{other}/assemblies/{assembly}/attendance", headers=other_admin
    )
    manual = client.post(
        f"/communities/{community}/assemblies/{assembly}/attendance/manual",
        json={"unit_id": str(foreign_unit)},
        headers=admin,
    )

    assert asked.status_code == 404
    assert manual.status_code == 404
    assert attendance_count(session_factory, community) == 0


def test_attendance_is_never_edited_or_deleted_by_the_application_role(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = open_world(
        client, session_factory, open_account, auth_headers, clock
    )
    client.post(
        f"/communities/{community}/assemblies/{assembly}/attendance/manual",
        json={"unit_id": str(ids[0])},
        headers=admin,
    )

    for statement in (
        "UPDATE assemblies.attendance SET method = 'manual'",
        "DELETE FROM assemblies.attendance",
    ):
        with session_factory() as session, pytest.raises(ProgrammingError):
            set_community_context(session, community)
            session.execute(text(statement))
    # And the database holds the shape: a manual entry names nobody, a scan names a person.
    with session_factory() as session, pytest.raises(IntegrityError):
        set_community_context(session, community)
        session.execute(
            text(
                "INSERT INTO assemblies.attendance (id, community_id, assembly_id, unit_id, "
                "method, registered_by, arrived_at) "
                "SELECT gen_random_uuid(), community_id, assembly_id, gen_random_uuid(), 'qr', "
                "gen_random_uuid(), now() FROM assemblies.attendance LIMIT 1"
            )
        )


def test_two_owners_and_the_administrator_registering_one_unit_at_once_register_it_once(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, assembly, ids = open_world(
        client, session_factory, open_account, auth_headers, clock
    )
    unit = UnitId(ids[0])
    _, second = member(session_factory, open_account, clock, community, "co@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, unit, second, ADMIN)
    first = rows(
        session_factory,
        community,
        f"SELECT person_id FROM residents.person_unit WHERE unit_id = '{unit}' "
        f"AND person_id <> '{second}'",
    )[0][0]
    competitors = 3
    start = Barrier(competitors)
    assembly_id = AssemblyId(UUID(assembly))

    def use(session: Session) -> Attendances:
        return Attendances(
            PostgresAssemblyRepository(session),
            PostgresAttendanceRepository(session),
            ResidentsOwners(session),
            PostgresProxyRepository(session),
            CopiedUnits(session),
            clock,
        )

    def arrive(n: int) -> bool:
        with session_factory() as session:
            set_community_context(session, community)
            attendances = use(session)
            code = attendances.code(community, assembly_id).value
            start.wait()  # everyone reaches the insert at the same moment
            if n < 2:  # the two owners scan
                person = (first, second)[n]
                registered = attendances.scan(
                    community,
                    assembly_id,
                    person_id=person,
                    account_id=person,
                    unit_id=unit,
                    code=code,
                )
            else:  # the administrator registers the same unit by hand
                registered = attendances.manual(
                    community, assembly_id, unit_id=unit, account_id=uuid4()
                )
            session.commit()
            return registered.created

    with ThreadPoolExecutor(max_workers=competitors) as pool:
        created = list(pool.map(arrive, range(competitors)))

    assert sorted(created) == [False] * (competitors - 1) + [True]
    assert attendance_count(session_factory, community) == 1
