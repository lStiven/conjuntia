"""Proxies against PostgreSQL (M11.3): who grants and revokes, the limit per holder, one proxy
per unit, closing at the opening, what the holder may do and what an owner's removal voids.
The two `(C)` tests fire the requests at the same moment."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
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
from tests.assemblies.integration.test_attendance import rows, scan, screen_code
from tests.assemblies.integration.test_convene import Headers, community_with_admin, convene
from tests.assemblies.integration.test_opening import open_it, opened_ready, units
from tests.residents.integration.support import ADMIN, member, people

from mi_conjunto.assemblies.adapters.postgres_repositories import (
    CommunityRulesInForce,
    PostgresAssemblyRepository,
    PostgresProxyCodeRepository,
    PostgresProxyRepository,
    PostgresUnitFacts,
    ResidentsOwners,
    ResidentsPeople,
)
from mi_conjunto.assemblies.adapters.reactions import VoidProxies
from mi_conjunto.assemblies.application.proxies import Proxies
from mi_conjunto.assemblies.application.proxy_codes import ProxyCodes
from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.assemblies.domain.proxy import HolderCode, ProxyRefused
from mi_conjunto.communities.api import CommunityId, UnitId, lock_unit
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.api import OwnerRemoved, PersonId, lock_person
from mi_conjunto.residents.domain.relations import RelationId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock


def person_of(session_factory: sessionmaker[Session], community: CommunityId, unit: UUID) -> UUID:
    with session_factory() as session:
        set_community_context(session, community)
        found = session.scalar(
            text(
                "SELECT person_id FROM residents.person_unit "
                "WHERE unit_id = :unit AND kind = 'owner'"
            ),
            {"unit": unit},
        )
    assert found is not None
    return UUID(str(found))


def remove_owner(
    session: Session, clock: ManualClock, community: CommunityId, unit: UUID, owner: UUID
) -> None:
    """What the administrator does when the unit is sold, with the reaction of this module, in
    the caller's transaction."""
    relation = session.scalar(
        text(
            "SELECT id FROM residents.person_unit "
            "WHERE unit_id = :unit AND person_id = :owner AND kind = 'owner'"
        ),
        {"unit": unit, "owner": owner},
    )
    assert relation is not None
    people(session, clock).close(community, UnitId(unit), RelationId(relation), ADMIN)
    VoidProxies(clock).on_owner_removed(
        session, OwnerRemoved(community, UnitId(unit), PersonId(owner), clock.now())
    )


def convened_world(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
    client: TestClient,
    rules: dict[str, Any] | None = None,
) -> tuple[CommunityId, dict[str, str], str, list[UUID]]:
    """Four owned units (o0..o3) and an assembly still waiting to open."""
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ids = units(session_factory, open_account, clock, community)
    if rules:
        assert (
            client.patch(f"/communities/{community}/rules", json=rules, headers=admin).status_code
            == 200
        )
    assembly = convene(client, admin, community, clock).json()["id"]
    return community, admin, str(assembly), ids


def grant(
    client: TestClient,
    who: dict[str, str],
    community: CommunityId,
    assembly: str,
    unit: UUID,
    holder: UUID | str,
) -> Any:
    """`holder`: the code of a resident, or the id of someone of the same unit."""
    named = {"holder_code": holder} if isinstance(holder, str) else {"grantee_person_id": holder}
    return client.post(
        f"/communities/{community}/assemblies/{assembly}/proxies",
        json={"unit_id": str(unit), **{field: str(value) for field, value in named.items()}},
        headers=who,
    )


def code_of(
    session_factory: sessionmaker[Session],
    clock: ManualClock,
    community: CommunityId,
    unit: UUID,
) -> str:
    """A new proxy code of the unit's owner, created as they would: it serves once."""
    person = person_of(session_factory, community, unit)
    with session_factory.begin() as session:
        set_community_context(session, community)
        codes = ProxyCodes(PostgresProxyCodeRepository(session), clock)
        return codes.change(community, person)


def revoke(
    client: TestClient, who: dict[str, str], community: CommunityId, assembly: str, proxy: str
) -> Any:
    return client.post(
        f"/communities/{community}/assemblies/{assembly}/proxies/{proxy}/revoke", headers=who
    )


def proxies_over(session: Session, clock: ManualClock) -> Proxies:
    return Proxies(
        PostgresAssemblyRepository(session),
        PostgresProxyRepository(session),
        PostgresProxyCodeRepository(session),
        ResidentsOwners(session),
        ResidentsPeople(session),
        PostgresUnitFacts(session),
        CommunityRulesInForce(session),
        clock,
    )


def test_an_owner_names_a_neighbour_and_each_side_sees_it(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    grantee = person_of(session_factory, community, ids[1])
    grantor = person_of(session_factory, community, ids[0])

    code = code_of(session_factory, clock, community, ids[1])
    made = grant(client, auth_headers("o0@example.com"), community, assembly, ids[0], code)

    assert made.status_code == 201, made.text
    body = made.json()
    assert (body["status"], body["grantor_person_id"], body["grantee_person_id"]) == (
        "granted",
        str(grantor),
        str(grantee),
    )
    path = f"/communities/{community}/assemblies/{assembly}/proxies"
    for who, expected in (
        (auth_headers("o0@example.com"), 1),  # the grantor
        (auth_headers("o1@example.com"), 1),  # the holder
        (auth_headers("o2@example.com"), 0),  # a bystander sees nothing of it
        (admin, 1),  # the convener sees every proxy
    ):
        assert len(client.get(path, headers=who).json()) == expected


def test_only_an_owner_of_the_unit_grants_a_proxy_for_it(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    grantee = code_of(session_factory, clock, community, ids[2])

    by_neighbour = grant(
        client, auth_headers("o1@example.com"), community, assembly, ids[0], grantee
    )
    by_admin = grant(client, admin, community, assembly, ids[0], grantee)

    assert refusal(by_neighbour) == refusal(by_admin) == (403, "not_your_unit")
    assert rows(session_factory, community, "SELECT 1 FROM assemblies.proxy") == []


def test_a_unit_has_one_proxy_until_it_is_revoked(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    owner = auth_headers("o0@example.com")
    first, second = (code_of(session_factory, clock, community, ids[n]) for n in (1, 2))

    one = grant(client, owner, community, assembly, ids[0], first)
    again = grant(client, owner, community, assembly, ids[0], second)
    taken_back = revoke(client, owner, community, assembly, one.json()["id"])
    replaced = grant(client, owner, community, assembly, ids[0], second)
    twice = revoke(client, owner, community, assembly, one.json()["id"])

    assert one.status_code == 201
    assert refusal(again) == (409, "unit_already_represented")
    assert taken_back.status_code == 200 and taken_back.json()["status"] == "revoked"
    assert taken_back.json()["ended_at"] is not None
    assert replaced.status_code == 201
    assert refusal(twice) == (409, "proxy_not_granted")


def test_only_who_granted_it_or_an_owner_of_the_unit_revokes(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    holder = code_of(session_factory, clock, community, ids[1])
    proxy = grant(
        client, auth_headers("o0@example.com"), community, assembly, ids[0], holder
    ).json()["id"]

    by_holder = revoke(client, auth_headers("o1@example.com"), community, assembly, proxy)
    by_stranger = revoke(client, auth_headers("o2@example.com"), community, assembly, proxy)
    by_admin = revoke(client, admin, community, assembly, proxy)
    unknown = revoke(client, auth_headers("o0@example.com"), community, assembly, str(uuid4()))

    assert refusal(by_holder) == refusal(by_stranger) == (403, "not_your_proxy")
    assert refusal(by_admin) == (403, "not_your_proxy")
    assert unknown.status_code == 404


def test_a_co_owner_revokes_the_proxy_the_other_one_granted_and_is_recorded(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    account, co_owner = member(session_factory, open_account, clock, community, "co@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, UnitId(ids[0]), co_owner, ADMIN)
    code = code_of(session_factory, clock, community, ids[1])
    given = grant(client, auth_headers("o0@example.com"), community, assembly, ids[0], code)

    revoked = revoke(
        client, auth_headers("co@example.com"), community, assembly, given.json()["id"]
    )

    assert (revoked.status_code, revoked.json()["status"]) == (200, "revoked")
    (stored,) = rows(session_factory, community, "SELECT ended_by FROM assemblies.proxy")
    assert stored.ended_by == account


def test_a_holder_over_the_communitys_limit_is_refused(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client, {"max_proxies_per_person": 1}
    )

    def code() -> str:
        return code_of(session_factory, clock, community, ids[3])

    first = grant(client, auth_headers("o0@example.com"), community, assembly, ids[0], code())
    second = grant(client, auth_headers("o1@example.com"), community, assembly, ids[1], code())
    freed = revoke(client, auth_headers("o0@example.com"), community, assembly, first.json()["id"])
    third = grant(client, auth_headers("o1@example.com"), community, assembly, ids[1], code())

    assert first.status_code == 201
    assert refusal(second) == (409, "proxy_limit_reached")
    assert freed.status_code == 200
    assert third.status_code == 201  # the place is free again


def test_proxies_close_when_the_assembly_opens(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ids = units(session_factory, open_account, clock, community)
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)
    holder = code_of(session_factory, clock, community, ids[1])
    owner = auth_headers("o0@example.com")
    proxy = grant(client, owner, community, assembly, ids[0], holder).json()["id"]
    other = auth_headers("o2@example.com")
    ended = grant(
        client,
        other,
        community,
        assembly,
        ids[2],
        code_of(session_factory, clock, community, ids[1]),
    ).json()["id"]
    assert revoke(client, other, community, assembly, ended).status_code == 200

    assert open_it(client, admin, community, assembly, 4).status_code == 200
    of_an_ended_one = revoke(client, other, community, assembly, ended)
    late_grant = grant(client, other, community, assembly, ids[2], holder)
    late_revoke = revoke(client, owner, community, assembly, proxy)

    assert refusal(late_grant) == refusal(late_revoke) == (409, "proxies_closed")
    # Whoever no longer has a proxy there is not told that the assembly opened.
    assert refusal(of_an_ended_one) == (409, "proxy_not_granted")
    states = rows(session_factory, community, "SELECT status FROM assemblies.proxy")
    assert {state.status for state in states} == {"granted", "revoked"}  # the earlier one stands


def test_the_holder_registers_the_unit_with_the_code_and_the_entry_names_who_is_represented(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ids = units(session_factory, open_account, clock, community)
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)
    holder, grantor = (person_of(session_factory, community, ids[n]) for n in (1, 0))
    holder_code = code_of(session_factory, clock, community, ids[1])
    given = grant(client, auth_headers("o0@example.com"), community, assembly, ids[0], holder_code)
    assert given.status_code == 201
    holder_code = code_of(session_factory, clock, community, ids[1])
    taken_back = grant(
        client, auth_headers("o2@example.com"), community, assembly, ids[2], holder_code
    )
    revoke(client, auth_headers("o2@example.com"), community, assembly, taken_back.json()["id"])
    assert open_it(client, admin, community, assembly, 4).status_code == 200
    code = screen_code(client, admin, community, assembly)

    by_holder = scan(client, auth_headers("o1@example.com"), community, assembly, ids[0], code)
    by_stranger = scan(client, auth_headers("o3@example.com"), community, assembly, ids[2], code)
    by_holder_of_revoked = scan(
        client, auth_headers("o1@example.com"), community, assembly, ids[2], code
    )

    assert by_holder.status_code == 201, by_holder.text
    assert by_holder.json()["representing_person_id"] == str(grantor)
    assert refusal(by_stranger) == (403, "not_your_unit")
    # A revoked proxy gives nothing.
    assert refusal(by_holder_of_revoked) == (403, "not_your_unit")
    entry = rows(
        session_factory,
        community,
        "SELECT person_id, representing_person_id FROM assemblies.attendance",
    )[0]
    assert (entry.person_id, entry.representing_person_id) == (holder, grantor)


def test_removing_the_owner_voids_what_they_granted_but_not_another_units(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    removed = person_of(session_factory, community, ids[0])
    for unit, who in ((ids[0], "o0@example.com"), (ids[1], "o1@example.com")):
        holder = code_of(session_factory, clock, community, ids[3])
        made = grant(client, auth_headers(who), community, assembly, unit, holder)
        assert made.status_code == 201
    clock.advance(timedelta(minutes=1))
    with session_factory.begin() as session:  # the owner of the first unit leaves
        set_community_context(session, community)
        remove_owner(session, clock, community, ids[0], removed)

    states = rows(
        session_factory, community, "SELECT unit_id, status, ended_at FROM assemblies.proxy"
    )
    assert {(state.unit_id, state.status) for state in states} == {
        (ids[0], "void"),
        (ids[1], "granted"),
    }
    assert [s.ended_at is not None for s in states if s.status == "void"] == [True]


def test_a_sale_registered_after_the_opening_leaves_the_unit_to_who_bought_it(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    """The administrator learns of the sale late, with the meeting already on."""
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ids = units(session_factory, open_account, clock, community)
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)
    seller = person_of(session_factory, community, ids[0])
    holder = code_of(session_factory, clock, community, ids[1])
    given = grant(client, auth_headers("o0@example.com"), community, assembly, ids[0], holder)
    assert given.status_code == 201
    assert open_it(client, admin, community, assembly, 4).status_code == 200
    _, buyer = member(session_factory, open_account, clock, community, "buys@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        remove_owner(session, clock, community, ids[0], seller)
        people(session, clock).register_owner(community, UnitId(ids[0]), buyer, ADMIN)
    code = screen_code(client, admin, community, assembly)

    by_holder = scan(client, auth_headers("o1@example.com"), community, assembly, ids[0], code)
    by_buyer = scan(client, auth_headers("buys@example.com"), community, assembly, ids[0], code)

    assert refusal(by_holder) == (403, "not_your_unit")
    assert by_buyer.status_code == 201, by_buyer.text


def test_who_owns_nothing_learns_nothing_of_an_assembly_by_trying_to_act_on_it(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ids = units(session_factory, open_account, clock, community)
    opened, admin = opened_ready(client, auth_headers, community, clock, admin)
    assert open_it(client, admin, community, opened, 4).status_code == 200
    waiting = str(convene(client, admin, community, clock).json()["id"])
    owner = person_of(session_factory, community, ids[0])
    _, relative = member(session_factory, open_account, clock, community, "home@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_household(
            community, UnitId(ids[0]), relative, sponsor_id=PersonId(owner), by=ADMIN
        )
    who = auth_headers("home@example.com")

    asked = [waiting, opened, str(uuid4())]
    granted = [grant(client, who, community, one, ids[0], owner) for one in asked]
    revoked = [revoke(client, who, community, one, str(uuid4())) for one in asked]

    assert [refusal(answer) for answer in granted] == [(403, "not_your_unit")] * 3
    assert [answer.status_code for answer in revoked] == [404] * 3
    assert len({answer.text for answer in granted}) == len({a.text for a in revoked}) == 1


def test_proxies_of_another_community_are_a_404(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    _community, _admin, assembly, _ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    other, other_admin = community_with_admin(
        session_factory, open_account, clock, auth_headers, "900123457-5", "other@example.com"
    )

    asked = client.get(f"/communities/{other}/assemblies/{assembly}/proxies", headers=other_admin)

    assert asked.status_code == 404


def test_an_assembly_that_does_not_exist_is_a_404(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, _assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    holder = code_of(session_factory, clock, community, ids[1])

    missing = grant(client, auth_headers("o0@example.com"), community, str(uuid4()), ids[0], holder)

    assert missing.status_code == 404


def test_the_application_role_never_deletes_or_rewrites_a_proxy(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    holder = code_of(session_factory, clock, community, ids[1])
    made = grant(client, auth_headers("o0@example.com"), community, assembly, ids[0], holder)
    assert made.status_code == 201

    for statement in (
        "DELETE FROM assemblies.proxy",
        "UPDATE assemblies.proxy SET grantee_person = gen_random_uuid()",
        "UPDATE assemblies.proxy SET unit_id = gen_random_uuid()",
    ):
        with pytest.raises(ProgrammingError), session_factory.begin() as session:
            set_community_context(session, community)
            session.execute(text(statement))


def test_three_owners_naming_one_holder_at_once_with_a_limit_of_two_leave_two(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    """(C) The count and the write of one holder's proxies run one at a time, under the lock of
    their person row: without it all three read "none held" and the limit is broken."""
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client, {"max_proxies_per_person": 2}
    )
    owners = [person_of(session_factory, community, ids[n]) for n in range(3)]
    holder = person_of(session_factory, community, ids[3])
    with session_factory.begin() as session:  # of the household of the three: named by id
        set_community_context(session, community)
        for unit, owner in zip(ids, owners, strict=False):
            people(session, clock).register_household(
                community, UnitId(unit), PersonId(holder), sponsor_id=PersonId(owner), by=ADMIN
            )
    start = Barrier(3)

    def name(n: int) -> str:
        with session_factory() as session:
            set_community_context(session, community)
            proxies = proxies_over(session, clock)
            start.wait()
            try:
                proxies.grant(
                    community,
                    AssemblyId(UUID(assembly)),
                    unit_id=UnitId(ids[n]),
                    grantor_person=owners[n],
                    holder=holder,
                    by_account=owners[n],
                )
            except ProxyRefused as refused:
                session.rollback()
                return refused.reason.value
            session.commit()
            return "granted"

    with ThreadPoolExecutor(max_workers=3) as pool:
        outcomes = sorted(pool.map(name, range(3)))

    assert outcomes == ["granted", "granted", "proxy_limit_reached"]
    granted = rows(
        session_factory, community, "SELECT 1 FROM assemblies.proxy WHERE status = 'granted'"
    )
    assert len(granted) == 2


def test_two_owners_of_one_unit_naming_different_holders_at_once_leave_one_proxy(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    """(C) Two co-owners name different holders in the same instant: the unit keeps one proxy.
    The grants of one unit queue on its row, and the partial unique index refuses the second."""
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    first_owner = person_of(session_factory, community, ids[0])
    _, co_owner = member(session_factory, open_account, clock, community, "co@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, UnitId(ids[0]), co_owner, ADMIN)
    holders = [code_of(session_factory, clock, community, ids[n]) for n in (1, 2)]
    grantors = [first_owner, co_owner]
    start = Barrier(2)

    def name(n: int) -> str:
        with session_factory() as session:
            set_community_context(session, community)
            proxies = proxies_over(session, clock)
            start.wait()
            try:
                proxies.grant(
                    community,
                    AssemblyId(UUID(assembly)),
                    unit_id=UnitId(ids[0]),
                    grantor_person=grantors[n],
                    holder=HolderCode(holders[n]),
                    by_account=grantors[n],
                )
            except ProxyRefused as refused:
                session.rollback()
                return refused.reason.value
            session.commit()
            return "granted"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(pool.map(name, range(2)))

    assert outcomes == ["granted", "unit_already_represented"]
    assert len(rows(session_factory, community, "SELECT 1 FROM assemblies.proxy")) == 1


def test_a_grant_waits_while_another_transaction_holds_the_holders_person_row(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    """(C) Deterministic: a transaction that holds the holder's row (as a grant between its
    count and its write does) makes another grant for the same holder wait. Without
    `lock_person` in `Proxies.grant` the second one would not wait."""
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client, {"max_proxies_per_person": 1}
    )
    person = person_of(session_factory, community, ids[3])
    holder = code_of(session_factory, clock, community, ids[3])
    owner = person_of(session_factory, community, ids[0])

    def grant_one() -> str:
        with session_factory() as session:
            set_community_context(session, community)
            try:
                proxies_over(session, clock).grant(
                    community,
                    AssemblyId(UUID(assembly)),
                    unit_id=UnitId(ids[0]),
                    grantor_person=owner,
                    holder=HolderCode(holder),
                    by_account=owner,
                )
            except ProxyRefused as refused:
                session.rollback()
                return refused.reason.value
            session.commit()
            return "granted"

    with session_factory() as holding:
        set_community_context(holding, community)
        assert lock_person(holding, community, PersonId(person))
        with ThreadPoolExecutor(max_workers=1) as pool:
            waiting = pool.submit(grant_one)
            with pytest.raises(FutureTimeout):
                waiting.result(timeout=1.5)
            holding.commit()
            assert waiting.result(timeout=30) == "granted"


def test_a_grant_made_while_the_owner_is_being_removed_gives_nothing(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    """(C) Deterministic: the grant waits for the removal, then finds that the unit is no longer
    theirs. Without the unit's lock its proxy would stay granted, after the reaction that voids
    them, and whoever bought the unit could not name anyone."""
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    seller = person_of(session_factory, community, ids[0])
    code = code_of(session_factory, clock, community, ids[1])

    with session_factory() as removing, ThreadPoolExecutor(max_workers=1) as pool:
        set_community_context(removing, community)
        assert lock_unit(removing, community, UnitId(ids[0]))
        waiting = pool.submit(
            grant, client, auth_headers("o0@example.com"), community, assembly, ids[0], code
        )
        with pytest.raises(FutureTimeout):
            waiting.result(timeout=1.5)
        clock.advance(timedelta(seconds=1))  # the removal is later than the request
        remove_owner(removing, clock, community, ids[0], seller)
        removing.commit()
        late = waiting.result(timeout=30)

    assert refusal(late) == (403, "not_your_unit")
    assert rows(session_factory, community, "SELECT 1 FROM assemblies.proxy") == []


def test_an_owner_removed_while_their_grant_is_being_written_leaves_it_void(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    """(C) Deterministic, the other order: the removal waits for the grant and then voids it.
    Without the unit's lock it would not see the proxy, which would stay granted."""
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    seller = person_of(session_factory, community, ids[0])
    code = code_of(session_factory, clock, community, ids[1])

    def remove() -> None:
        with session_factory.begin() as session:
            set_community_context(session, community)
            remove_owner(session, clock, community, ids[0], seller)

    with session_factory() as granting, ThreadPoolExecutor(max_workers=1) as pool:
        set_community_context(granting, community)
        proxies_over(granting, clock).grant(
            community,
            AssemblyId(UUID(assembly)),
            unit_id=UnitId(ids[0]),
            grantor_person=seller,
            holder=HolderCode(code),
            by_account=seller,
        )
        waiting = pool.submit(remove)
        with pytest.raises(FutureTimeout):
            waiting.result(timeout=1.5)
        granting.commit()
        waiting.result(timeout=30)

    states = rows(session_factory, community, "SELECT status FROM assemblies.proxy")
    assert [state.status for state in states] == ["void"]
