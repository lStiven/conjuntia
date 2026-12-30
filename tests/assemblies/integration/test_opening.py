"""Opening an assembly against PostgreSQL (M11.2): what it copies, what must hold, what it
refuses, and that the copy never changes."""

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
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session, sessionmaker
from tests.assemblies.integration.refusals import refusal
from tests.assemblies.integration.test_convene import (
    Headers,
    community_with_admin,
    convene,
    own,
)
from tests.residents.integration.support import new_unit

from mi_conjunto.assemblies.adapters.postgres_repositories import (
    CommunityCensus,
    CommunityRulesInForce,
    PostgresAssemblyOpenings,
    PostgresAssemblyRepository,
)
from mi_conjunto.assemblies.application.opening import OpenAssembly
from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.assemblies.domain.opening import NotConvened
from mi_conjunto.communities.api import CommunityId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock


def units(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
    community: CommunityId,
    coefficients: tuple[str, ...] = ("25", "25", "25", "25"),
) -> list[UUID]:
    """One owned unit per coefficient (so the notice has recipients): unit 1 is of o0@example.com,
    called "Owner 0", and so on."""
    made: list[UUID] = []
    for index, coefficient in enumerate(coefficients):
        number = str(index + 1)
        email, name = f"o{index}@example.com", f"Owner {index}"
        own(session_factory, open_account, clock, community, number, email, name)
        # `own` created the unit with the default coefficient: set the one this test wants.
        with session_factory.begin() as session:
            set_community_context(session, community)
            session.execute(
                text("UPDATE communities.unit SET coefficient = :c WHERE number = :n"),
                {"c": coefficient, "n": number},
            )
            made.append(
                session.scalar(
                    text("SELECT id FROM communities.unit WHERE number = :n"), {"n": number}
                )
            )
    return made


def opened_ready(
    client: TestClient,
    auth_headers: Headers,
    community: CommunityId,
    clock: ManualClock,
    admin: dict[str, str],
) -> tuple[str, dict[str, str]]:
    """Convenes an assembly in 20 days and moves the clock to its scheduled time: the deadline
    (1 day before) has passed and it is the day it opens on.
    The administrator signs in again: the access token of before the jump has expired."""
    made = convene(client, admin, community, clock).json()["id"]
    clock.advance(timedelta(days=20))
    return str(made), auth_headers("admin@example.com")


def open_it(
    client: TestClient, admin: dict[str, str], community: CommunityId, assembly: str, confirmed: int
) -> Any:
    return client.post(
        f"/communities/{community}/assemblies/{assembly}/open",
        json={"units_confirmed": confirmed},
        headers=admin,
    )


def rows(session_factory: sessionmaker[Session], community: CommunityId, sql: str) -> list[Any]:
    with session_factory() as session:
        set_community_context(session, community)
        return list(session.execute(text(sql)).all())


def test_opening_copies_the_rules_the_coefficients_and_who_may_vote(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ids = units(session_factory, open_account, clock, community)
    owing = ids[0]
    marked = client.post(
        f"/communities/{community}/account-status/units/{owing}/items",
        json={"kind": "fine", "reason": "Multa"},
        headers=admin,
    )
    assert marked.status_code == 201, marked.text
    clock.advance(timedelta(minutes=1))  # the item is visible from its commit
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)

    opened = open_it(client, admin, community, assembly, 4)

    assert opened.status_code == 200, opened.text
    body = opened.json()
    assert body["status"] == "open"
    assert body["units_confirmed"] == 4
    assert body["coefficient_total"] == "100.000000"
    copies = rows(
        session_factory,
        community,
        "SELECT unit_id, coefficient, may_vote FROM assemblies.assembly_unit",
    )
    assert len(copies) == 4
    assert {str(unit): vote for unit, _, vote in copies} == {
        str(unit): unit != owing for unit in ids
    }  # the unit that owes attends but may not vote (rule 8, off by default)
    snapshot = rows(session_factory, community, "SELECT rules FROM assemblies.assembly")[0][0]
    assert snapshot["min_notice_days"] == 15
    assert snapshot["coefficient_tolerance"] == "0.050"
    assert snapshot["outstanding_items_deadline_days"] == 1


def test_the_copy_does_not_change_when_the_rules_or_a_coefficient_change_later(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ids = units(session_factory, open_account, clock, community)
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)
    assert open_it(client, admin, community, assembly, 4).status_code == 200

    rules = client.patch(
        f"/communities/{community}/rules", json={"max_proxies_per_person": 5}, headers=admin
    )
    unit = client.patch(
        f"/communities/{community}/units/{ids[0]}", json={"coefficient": "10"}, headers=admin
    )

    assert rules.status_code == unit.status_code == 200, (rules.text, unit.text)
    snapshot = rows(session_factory, community, "SELECT rules FROM assemblies.assembly")[0][0]
    assert snapshot["max_proxies_per_person"] == 2  # the rule in force when it opened
    first = rows(
        session_factory,
        community,
        f"SELECT coefficient FROM assemblies.assembly_unit WHERE unit_id = '{ids[0]}'",
    )
    assert str(first[0][0]) == "25.000000"


def test_a_unit_with_outstanding_items_may_vote_when_the_community_allows_it(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ids = units(session_factory, open_account, clock, community)
    assert (
        client.patch(
            f"/communities/{community}/rules",
            json={"unit_with_outstanding_items_may_vote": True},
            headers=admin,
        ).status_code
        == 200
    )
    client.post(
        f"/communities/{community}/account-status/units/{ids[1]}/items",
        json={"kind": "fine", "reason": "Multa"},
        headers=admin,
    )
    clock.advance(timedelta(minutes=1))
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)

    assert open_it(client, admin, community, assembly, 4).status_code == 200

    assert all(
        vote
        for _, _, vote in rows(
            session_factory,
            community,
            "SELECT unit_id, coefficient, may_vote FROM assemblies.assembly_unit",
        )
    )


def test_a_unit_that_got_into_good_standing_after_the_deadline_still_may_not_vote(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ids = units(session_factory, open_account, clock, community)
    item = client.post(
        f"/communities/{community}/account-status/units/{ids[2]}/items",
        json={"kind": "fine", "reason": "Multa"},
        headers=admin,
    ).json()["id"]
    clock.advance(timedelta(minutes=1))
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)  # deadline past
    paid = client.post(f"/communities/{community}/account-status/items/{item}/close", headers=admin)
    assert paid.status_code == 200, paid.text
    clock.advance(timedelta(minutes=1))

    assert open_it(client, admin, community, assembly, 4).status_code == 200

    copies = {
        str(unit): vote
        for unit, _, vote in rows(
            session_factory,
            community,
            "SELECT unit_id, coefficient, may_vote FROM assemblies.assembly_unit",
        )
    }
    assert copies[str(ids[2])] is False  # paying after the deadline does not give the vote back


@pytest.mark.parametrize(
    ("coefficients", "confirmed", "why"),
    [
        (("25", "25", "25", "25"), 3, "units_mismatch"),  # the administrator counted wrong
        # 99 % is outside the 0.05 % tolerance
        (("25", "25", "25", "24"), 4, "coefficients_out_of_tolerance"),
        (("25", "25", "25", "25.04"), 4, None),  # 100.04 % is inside it
    ],
)
def test_opening_needs_the_units_confirmed_and_the_coefficients_within_tolerance(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
    coefficients: tuple[str, ...],
    confirmed: int,
    why: str | None,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    units(session_factory, open_account, clock, community, coefficients)
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)

    answer = open_it(client, admin, community, assembly, confirmed)

    if why is None:
        assert answer.status_code == 200, answer.text
        return
    assert refusal(answer) == (409, why)
    status = rows(session_factory, community, "SELECT status FROM assemblies.assembly")[0][0]
    assert status == "convened"  # nothing was written
    assert rows(session_factory, community, "SELECT 1 FROM assemblies.assembly_unit") == []


def test_it_cannot_open_before_the_good_standing_deadline(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    units(session_factory, open_account, clock, community)
    assembly = convene(client, admin, community, clock).json()["id"]  # 20 days ahead

    early = open_it(client, admin, community, assembly, 4)

    assert refusal(early) == (409, "deadline_not_reached")
    assert "cannot open before" in early.json()["detail"]["message"]


def test_it_opens_only_on_its_scheduled_day(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    units(session_factory, open_account, clock, community)
    assembly = convene(client, admin, community, clock).json()["id"]  # 20 days ahead, 10:00

    clock.advance(timedelta(days=19, hours=12))  # the deadline passed, the day has not come
    admin = auth_headers("admin@example.com")
    early = open_it(client, admin, community, assembly, 4)
    clock.advance(timedelta(days=1, hours=2))  # past midnight: the assembly's day is over
    admin = auth_headers("admin@example.com")
    late = open_it(client, admin, community, assembly, 4)

    assert refusal(early) == refusal(late) == (409, "not_the_day")
    assert "has not arrived" in early.json()["detail"]["message"]
    assert "has passed" in late.json()["detail"]["message"]
    status = rows(session_factory, community, "SELECT status FROM assemblies.assembly")[0].status
    assert status == "convened"


def test_an_assembly_opens_once_and_only_for_who_convenes(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    units(session_factory, open_account, clock, community)
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)
    owner = auth_headers("o0@example.com")

    assert open_it(client, owner, community, assembly, 4).status_code == 403
    assert open_it(client, admin, community, assembly, 4).status_code == 200
    again = open_it(client, admin, community, assembly, 4)

    assert refusal(again) == (409, "not_convened")
    assert open_it(client, admin, community, str(uuid4()), 4).status_code == 404


def test_the_application_role_cannot_rewrite_what_an_assembly_copied(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    units(session_factory, open_account, clock, community)
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)
    assert open_it(client, admin, community, assembly, 4).status_code == 200

    for statement in (
        "UPDATE assemblies.assembly_unit SET may_vote = true",
        "DELETE FROM assemblies.assembly_unit",
        "UPDATE assemblies.assembly SET title = 'Otro'",
        "UPDATE assemblies.assembly SET scheduled_at = scheduled_at",
    ):
        with session_factory() as session, pytest.raises(ProgrammingError):
            set_community_context(session, community)
            session.execute(text(statement))


def test_two_simultaneous_openings_have_one_winner_and_one_copy(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    client: TestClient,
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    units(session_factory, open_account, clock, community)
    made, _ = opened_ready(client, auth_headers, community, clock, admin)
    assembly = AssemblyId(UUID(made))
    competitors = 4
    start = Barrier(competitors)

    def open_now(n: int) -> str:
        with session_factory() as session:
            set_community_context(session, community)
            use = OpenAssembly(
                PostgresAssemblyRepository(session),
                PostgresAssemblyOpenings(session),
                CommunityCensus(session),
                CommunityRulesInForce(session),
                clock,
            )
            start.wait()
            try:
                use(community, assembly, 4)
            except NotConvened as refused:
                session.rollback()
                return refused.reason.value
            session.commit()
            return "opened"

    with ThreadPoolExecutor(max_workers=competitors) as pool:
        outcomes = sorted(pool.map(open_now, range(competitors)))

    assert outcomes == ["not_convened"] * (competitors - 1) + ["opened"]
    assert len(rows(session_factory, community, "SELECT 1 FROM assemblies.assembly_unit")) == 4


def test_the_other_communitys_units_are_never_copied(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    mine, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    theirs, _ = community_with_admin(
        session_factory, open_account, clock, auth_headers, "900123457-5", "other@example.com"
    )
    units(session_factory, open_account, clock, mine)
    new_unit(session_factory, theirs, "9", coefficient="50")
    assembly, admin = opened_ready(client, auth_headers, mine, clock, admin)

    assert open_it(client, admin, mine, assembly, 4).status_code == 200  # theirs is not counted

    assert len(rows(session_factory, mine, "SELECT 1 FROM assemblies.assembly_unit")) == 4


def test_an_assembly_that_has_not_opened_can_be_cancelled_once_and_only_by_the_convener(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    units(session_factory, open_account, clock, community)
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)
    path = f"/communities/{community}/assemblies/{assembly}/cancel"
    assert client.post(path, headers=auth_headers("o0@example.com")).status_code == 403
    cancelled = client.post(path, headers=admin)
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    already_cancelled = client.post(path, headers=admin)
    assert refusal(already_cancelled) == (409, "assembly_not_convened")
    never_opens = open_it(client, admin, community, assembly, 4)
    assert refusal(never_opens) == (409, "not_convened")
    missing = f"/communities/{community}/assemblies/{uuid4()}/cancel"
    assert client.post(missing, headers=admin).status_code == 404
