"""The proxy code and the names in the proxies against PostgreSQL (B2 and B3): creating and
changing the code, whom it names, whom an id names, who reads which names, isolation, and the
`(C)` cases. The rules that need no database are in `unit/test_proxy_code.py`."""

from __future__ import annotations

import logging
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
from tests.assemblies.integration.test_convene import Headers, community_with_admin, convene, own
from tests.assemblies.integration.test_opening import open_it, rows
from tests.assemblies.integration.test_proxies import (
    convened_world,
    grant,
    person_of,
    proxies_over,
    revoke,
)
from tests.residents.integration.support import (
    ADMIN,
    GRANTOR,
    member,
    new_community,
    people,
    roles,
)

from mi_conjunto.assemblies.adapters.postgres_repositories import PostgresProxyCodeRepository
from mi_conjunto.assemblies.adapters.reactions import VoidProxies
from mi_conjunto.assemblies.application.proxies import HolderNotFound
from mi_conjunto.assemblies.application.proxy_codes import ProxyCodes
from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.assemblies.domain.proxy import HolderCode
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.api import OwnerRemoved, PersonId, lock_person
from mi_conjunto.residents.domain.roles import GUARD
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

CODES = "SELECT person_id, code FROM assemblies.proxy_code"


def new_code(client: TestClient, who: dict[str, str], community: CommunityId) -> str:
    made = client.post(f"/communities/{community}/proxy-code", headers=who)
    assert made.status_code == 200, made.text
    return str(made.json()["code"])


def look_up(
    client: TestClient, who: dict[str, str], community: CommunityId, assembly: str, code: str
) -> Any:
    return client.post(
        f"/communities/{community}/assemblies/{assembly}/proxies/holder",
        json={"code": code},
        headers=who,
    )


def relative(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
    community: CommunityId,
    unit: UUID,
    email: str,
    name: str,
) -> PersonId:
    """Someone of the household of the unit's owner: a resident who owns nothing."""
    sponsor = person_of(session_factory, community, unit)
    _, person = member(session_factory, open_account, clock, community, email, name)
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_household(
            community, UnitId(unit), person, sponsor_id=PersonId(sponsor), by=ADMIN
        )
    return person


def leave(
    session_factory: sessionmaker[Session],
    clock: ManualClock,
    community: CommunityId,
    person: UUID,
) -> None:
    clock.advance(timedelta(minutes=1))
    with session_factory.begin() as session:
        set_community_context(session, community)
        session.execute(
            text("UPDATE residents.person_unit SET valid_until = :now WHERE person_id = :person"),
            {"now": clock.now(), "person": person},
        )


def test_a_resident_creates_their_code_and_changing_it_ends_the_earlier_one(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    holder, owner = auth_headers("o1@example.com"), auth_headers("o0@example.com")
    path = f"/communities/{community}/proxy-code"

    assert client.get(path, headers=holder).json() == {"code": None}
    assert rows(session_factory, community, CODES) == []  # reading wrote nothing

    first, second = (new_code(client, holder, community) for _ in range(2))

    assert client.get(path, headers=holder).json() == {"code": second}
    person = person_of(session_factory, community, ids[1])
    assert [tuple(row) for row in rows(session_factory, community, CODES)] == [(person, second)]
    assert look_up(client, owner, community, assembly, first).status_code == 404
    assert look_up(client, owner, community, assembly, second).json() == {"name": "Owner 1"}


def test_a_code_gives_one_proxy_and_only_granting_it_spends_it(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    holder, owner = auth_headers("o1@example.com"), auth_headers("o0@example.com")
    neighbour = auth_headers("o2@example.com")
    path = f"/communities/{community}/proxy-code"
    other = new_code(client, auth_headers("o3@example.com"), community)
    taken = grant(client, neighbour, community, assembly, ids[2], other)
    code = new_code(client, holder, community)

    look_up(client, owner, community, assembly, code)
    refused = grant(client, neighbour, community, assembly, ids[2], code)
    assert refusal(refused) == (409, "unit_already_represented")
    assert client.get(path, headers=holder).json() == {"code": code}  # still theirs to use
    given = grant(client, owner, community, assembly, ids[0], code)
    assert given.status_code == 201, given.text

    # Spent: for its person, for a look up and for another grant, also once it is revoked.
    revoke(client, neighbour, community, assembly, taken.json()["id"])
    assert client.get(path, headers=holder).json() == {"code": None}
    assert refusal(look_up(client, owner, community, assembly, code)) == (404, "holder_not_found")
    revoke(client, owner, community, assembly, given.json()["id"])
    for who, unit in ((neighbour, ids[2]), (owner, ids[0])):
        again = grant(client, who, community, assembly, unit, code)
        assert refusal(again) == (404, "holder_not_found")
    # Another one names them again.
    fresh = new_code(client, holder, community)
    assert grant(client, owner, community, assembly, ids[0], fresh).status_code == 201


def test_a_code_nobody_used_ends_when_an_assembly_of_the_community_opens(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    unused = new_code(client, auth_headers("o1@example.com"), community)
    clock.advance(timedelta(days=20))
    admin, owner, holder = (auth_headers(f"{who}@example.com") for who in ("admin", "o0", "o1"))
    later = convene(client, admin, community, clock).json()["id"]
    path = f"/communities/{community}/proxy-code"

    waiting = look_up(client, owner, community, later, unused)
    assert open_it(client, admin, community, assembly, 4).status_code == 200
    clock.advance(timedelta(seconds=1))
    ended = [
        look_up(client, owner, community, later, unused),
        grant(client, owner, community, later, ids[0], unused),
    ]

    assert waiting.json() == {"name": "Owner 1"}  # until then it serves for any assembly
    assert [refusal(answer) for answer in ended] == [(404, "holder_not_found")] * 2
    assert client.get(path, headers=holder).json() == {"code": None}
    fresh = new_code(client, holder, community)  # one made afterwards serves for the next
    assert grant(client, owner, community, later, ids[0], fresh).status_code == 201


def test_only_someone_related_to_a_unit_has_a_code(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, _assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    _, guard = member(session_factory, open_account, clock, community, "guard@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = roles(session, clock)
        use.assign(community, GRANTOR, guard, use.seed_system_roles(community)[GUARD].id, None)
    relative(session_factory, open_account, clock, community, ids[0], "gone@example.com", "Gil Ido")
    new_code(client, auth_headers("gone@example.com"), community)
    leave(
        session_factory,
        clock,
        community,
        person_named(session_factory, community, "Gil Ido"),
    )
    path = f"/communities/{community}/proxy-code"
    staff, gone = auth_headers("guard@example.com"), auth_headers("gone@example.com")
    open_account("root@example.com", administrator=True)
    platform = auth_headers("root@example.com")

    for ask in (client.get, client.post):
        assert refusal(ask(path, headers=staff)) == (403, "not_a_resident")
        assert ask(path, headers=gone).status_code == 404  # no longer a member of the community
    assert refusal(client.get(path, headers=platform)) == (403, "not_a_resident")


def person_named(session_factory: sessionmaker[Session], community: CommunityId, name: str) -> UUID:
    (found,) = rows(
        session_factory,
        community,
        f"SELECT id FROM residents.person WHERE full_name = '{name}'",
    )
    return UUID(str(found.id))


def test_an_owner_names_with_the_code_a_resident_of_another_unit_who_then_reads_the_assembly(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    relative(
        session_factory, open_account, clock, community, ids[1], "rita@example.com", "Rita Paz"
    )
    owner, holder = auth_headers("o0@example.com"), auth_headers("rita@example.com")
    code = new_code(client, holder, community)
    typed = f" {code[:4].lower()} {code[4:].lower()} "
    detail = f"/communities/{community}/assemblies/{assembly}"
    assert client.get(detail, headers=holder).status_code == 404

    confirmed = look_up(client, owner, community, assembly, typed)
    made = grant(client, owner, community, assembly, ids[0], typed)

    assert confirmed.json() == {"name": "Rita Paz"}
    assert made.status_code == 201, made.text
    body = made.json()
    assert (body["tower"], body["number"]) == ("A", "1")
    assert (body["grantor_name"], body["grantee_name"]) == ("Owner 0", "Rita Paz")
    # The holder owns nothing and reads this assembly by the proxy alone.
    assert client.get(detail, headers=holder).status_code == 200
    (listed,) = client.get(f"/communities/{community}/assemblies", headers=holder).json()
    assert listed["id"] == assembly


def test_a_code_that_names_nobody_here_answers_the_same_whatever_the_cause(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    gone = relative(
        session_factory, open_account, clock, community, ids[1], "gone@example.com", "Gil Ido"
    )
    other, _ = community_with_admin(
        session_factory, open_account, clock, auth_headers, "900123457-5", "other@example.com"
    )
    own(session_factory, open_account, clock, other, "1", "far@example.com", "Fara Lejos")
    owner = auth_headers("o0@example.com")
    caplog.set_level(logging.INFO)
    codes = {
        "former resident": new_code(client, auth_headers("gone@example.com"), community),
        "another community": new_code(client, auth_headers("far@example.com"), other),
        "unknown": "ZZZZZZZZ",
        "malformed": "R4TN-6HYP",
    }
    leave(session_factory, clock, community, gone)
    mine = new_code(client, owner, community)

    bodies = []
    for code in codes.values():
        for answer in (
            look_up(client, owner, community, assembly, code),
            grant(client, owner, community, assembly, ids[0], code),
        ):
            assert refusal(answer) == (404, "holder_not_found")
            bodies.append(answer.text)
    itself = [
        look_up(client, owner, community, assembly, mine),
        grant(client, owner, community, assembly, ids[0], mine),
    ]

    assert len(set(bodies)) == 1  # nothing tells the causes apart
    assert [answer.status_code for answer in itself] == [422, 422]
    assert rows(session_factory, community, "SELECT 1 FROM assemblies.proxy") == []
    said = caplog.text + "".join(bodies) + "".join(answer.text for answer in itself)
    for secret in (*codes.values(), mine, "Gil Ido", "Fara Lejos", "Owner 0"):
        assert secret not in said


def test_naming_takes_exactly_one_of_the_code_and_the_id(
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
    code = new_code(client, auth_headers("o1@example.com"), community)
    neighbour = str(person_of(session_factory, community, ids[1]))

    for named in (
        {},
        {"holder_code": None, "grantee_person_id": None},
        {"holder_code": code, "grantee_person_id": neighbour},
    ):
        answer = client.post(
            f"/communities/{community}/assemblies/{assembly}/proxies",
            json={"unit_id": str(ids[0]), **named},
            headers=owner,
        )
        assert answer.status_code == 422
        assert code not in answer.text


def test_an_id_names_only_someone_of_the_same_unit(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    at_home = relative(
        session_factory, open_account, clock, community, ids[0], "rita@example.com", "Rita Paz"
    )
    neighbour = person_of(session_factory, community, ids[1])
    owner = auth_headers("o0@example.com")

    by_id = grant(client, owner, community, assembly, ids[0], neighbour)
    unknown = grant(client, owner, community, assembly, ids[0], uuid4())
    of_the_unit = grant(client, owner, community, assembly, ids[0], at_home)

    assert refusal(by_id) == (404, "holder_not_found")
    assert by_id.json() == unknown.json()  # the id of a neighbour says nothing
    assert of_the_unit.status_code == 201
    assert of_the_unit.json()["grantee_name"] == "Rita Paz"


def test_only_an_owner_looks_a_code_up(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    relative(
        session_factory, open_account, clock, community, ids[1], "rita@example.com", "Rita Paz"
    )
    code = new_code(client, auth_headers("o1@example.com"), community)

    for who in (admin, auth_headers("rita@example.com")):
        answer = look_up(client, who, community, assembly, code)
        assert refusal(answer) == (403, "not_your_unit")


def test_each_person_reads_the_names_of_the_proxies_that_are_theirs(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    _, co_owner = member(session_factory, open_account, clock, community, "co@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, UnitId(ids[0]), co_owner, ADMIN)
    owner = auth_headers("o0@example.com")
    first = grant(
        client,
        owner,
        community,
        assembly,
        ids[0],
        new_code(client, auth_headers("o1@example.com"), community),
    )
    revoke(client, owner, community, assembly, first.json()["id"])
    grant(
        client,
        owner,
        community,
        assembly,
        ids[0],
        new_code(client, auth_headers("o2@example.com"), community),
    )

    def read(who: dict[str, str]) -> set[tuple[str, ...]]:
        answer = client.get(f"/communities/{community}/assemblies/{assembly}/proxies", headers=who)
        assert answer.status_code == 200
        keys = ("tower", "number", "grantor_name", "grantee_name", "status")
        return {tuple(proxy[key] for key in keys) for proxy in answer.json()}

    revoked = ("A", "1", "Owner 0", "Owner 1", "revoked")
    granted = ("A", "1", "Owner 0", "Owner 2", "granted")
    assert read(admin) == {revoked, granted}
    assert read(owner) == {revoked, granted}
    assert read(auth_headers("co@example.com")) == {revoked, granted}  # they may revoke it
    assert read(auth_headers("o2@example.com")) == {granted}  # who holds it
    assert read(auth_headers("o1@example.com")) == set()  # who no longer does
    assert read(auth_headers("o3@example.com")) == set()


def test_who_buys_a_unit_does_not_read_the_proxies_of_who_sold_it(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    neighbour = new_code(client, auth_headers("o1@example.com"), community)
    earlier = grant(
        client, auth_headers("o0@example.com"), community, assembly, ids[0], neighbour
    ).json()["id"]
    seller = PersonId(person_of(session_factory, community, ids[0]))
    clock.advance(timedelta(minutes=1))
    _, buyer = member(session_factory, open_account, clock, community, "buys@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, UnitId(ids[0]), buyer, ADMIN)
        session.execute(
            text("UPDATE residents.person_unit SET valid_until = :now WHERE person_id = :person"),
            {"now": clock.now(), "person": seller},
        )
        VoidProxies(clock).on_owner_removed(
            session, OwnerRemoved(community, UnitId(ids[0]), seller, clock.now())
        )
    path = f"/communities/{community}/assemblies/{assembly}/proxies"
    owner = auth_headers("buys@example.com")

    on_buying = client.get(path, headers=owner).json()
    fresh = new_code(client, auth_headers("o1@example.com"), community)
    own_one = grant(client, owner, community, assembly, ids[0], fresh).json()["id"]

    assert on_buying == []
    assert [proxy["id"] for proxy in client.get(path, headers=owner).json()] == [own_one]
    # Nothing is lost: whoever convenes still reads both.
    everything = client.get(path, headers=admin).json()
    assert {proxy["id"] for proxy in everything} == {earlier, own_one}


def test_a_code_is_of_one_person_of_one_community_and_is_never_deleted_or_handed_over(
    session_factory: sessionmaker[Session],
) -> None:
    here, there = new_community(session_factory), new_community(session_factory, "900123457-5")
    insert = text(
        "INSERT INTO assemblies.proxy_code VALUES (:community, gen_random_uuid(), :code, now())"
    )
    for community in (here, there):  # the same code in two communities names two persons
        with session_factory.begin() as session:
            set_community_context(session, community)
            session.execute(insert, {"community": community, "code": "R4TN6HYP"})

    assert len(rows(session_factory, here, CODES)) == 1  # with no filter in the query
    for statement in (
        "DELETE FROM assemblies.proxy_code",
        "UPDATE assemblies.proxy_code SET person_id = gen_random_uuid()",
    ):
        with pytest.raises(ProgrammingError), session_factory.begin() as session:
            set_community_context(session, here)
            session.execute(text(statement))
    with pytest.raises(ProgrammingError), session_factory.begin() as session:
        set_community_context(session, here)
        session.execute(insert, {"community": there, "code": "NNNNNNNN"})


def test_two_simultaneous_first_codes_of_one_person_leave_the_one_that_is_read_afterwards(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    """(C) One row per person: both requests are answered and the last one stands."""
    community, person = new_community(session_factory), uuid4()
    start = Barrier(2)

    def change(_: int) -> str:
        with session_factory() as session:
            set_community_context(session, community)
            codes = ProxyCodes(PostgresProxyCodeRepository(session), clock)
            start.wait()
            code = codes.change(community, person)
            session.commit()
            return code

    with ThreadPoolExecutor(max_workers=2) as pool:
        answered = set(pool.map(change, range(2)))

    ((owner, stored),) = rows(session_factory, community, CODES)
    assert len(answered) == 2
    assert owner == person
    assert stored in answered
    with session_factory() as session:
        set_community_context(session, community)
        codes = ProxyCodes(PostgresProxyCodeRepository(session), clock)
        assert codes.of(community, person) == stored


def test_two_people_drawing_the_same_code_at_once_end_with_different_ones(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    """(C) The unique constraint decides; the loser draws again in the same transaction."""
    community = new_community(session_factory)
    start = Barrier(2)

    def change(own_second: str) -> str:
        drawn = iter(["AAAAAAAA", own_second])
        with session_factory() as session:
            set_community_context(session, community)
            repository = PostgresProxyCodeRepository(session)
            start.wait()
            code = ProxyCodes(repository, clock, lambda: next(drawn)).change(community, uuid4())
            session.commit()
            return code

    with ThreadPoolExecutor(max_workers=2) as pool:
        answered = list(pool.map(change, ["NNNNNNNN", "QQQQQQQQ"]))

    stored = {row.code for row in rows(session_factory, community, CODES)}
    assert stored == set(answered)
    assert "AAAAAAAA" in stored and len(stored) == 2


def test_two_owners_using_one_code_at_once_leave_one_proxy(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    """(C) The conditional update that spends the code has one winner."""
    code = new_code(client, auth_headers("o3@example.com"), community)
    owners = [person_of(session_factory, community, ids[n]) for n in range(2)]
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
                    unit_id=UnitId(ids[n]),
                    grantor_person=owners[n],
                    holder=HolderCode(code),
                    by_account=owners[n],
                )
            except HolderNotFound as refused:
                session.rollback()
                return refused.reason.value
            session.commit()
            return "granted"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(pool.map(name, range(2)))

    assert outcomes == ["granted", "holder_not_found"]
    assert len(rows(session_factory, community, "SELECT 1 FROM assemblies.proxy")) == 1


def test_a_code_read_before_an_assembly_opens_and_used_after_it_names_nobody(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    """(C) Deterministic: the grant for a later assembly has read the code and waits for its
    holder's row while another assembly opens, which ends the code."""
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    code = new_code(client, auth_headers("o1@example.com"), community)
    clock.advance(timedelta(days=20))
    admin, owner = auth_headers("admin@example.com"), auth_headers("o0@example.com")
    later = convene(client, admin, community, clock).json()["id"]
    holder = person_of(session_factory, community, ids[1])

    with session_factory() as holding:
        set_community_context(holding, community)
        assert lock_person(holding, community, PersonId(holder))
        with ThreadPoolExecutor(max_workers=1) as pool:
            waiting = pool.submit(grant, client, owner, community, later, ids[0], code)
            with pytest.raises(FutureTimeout):
                waiting.result(timeout=1.5)
            assert open_it(client, admin, community, assembly, 4).status_code == 200
            holding.commit()
            refused = waiting.result(timeout=30)

    assert refusal(refused) == (404, "holder_not_found")
    assert rows(session_factory, community, "SELECT 1 FROM assemblies.proxy") == []


def test_a_code_changed_and_given_to_someone_else_while_it_is_used_names_nobody(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    """(C) Deterministic: the grant has read the code and waits for its holder's row while the
    code changes hands. It names neither who had it nor who has it now, whose code is intact."""
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    grantor, holder, other = (person_of(session_factory, community, ids[n]) for n in range(3))

    def give(person: UUID, code: str) -> None:
        with session_factory.begin() as session:
            set_community_context(session, community)
            repository = PostgresProxyCodeRepository(session)
            assert repository.save(community, person, code, at=clock.now())

    def name() -> str:
        with session_factory() as session:
            set_community_context(session, community)
            with pytest.raises(HolderNotFound) as refused:
                proxies_over(session, clock).grant(
                    community,
                    AssemblyId(UUID(assembly)),
                    unit_id=UnitId(ids[0]),
                    grantor_person=grantor,
                    holder=HolderCode("AAAAAAAA"),
                    by_account=grantor,
                )
            session.commit()  # even so, nothing was written
            return refused.value.reason.value

    give(holder, "AAAAAAAA")
    with session_factory() as holding:
        set_community_context(holding, community)
        assert lock_person(holding, community, PersonId(holder))
        with ThreadPoolExecutor(max_workers=1) as pool:
            waiting = pool.submit(name)
            with pytest.raises(FutureTimeout):
                waiting.result(timeout=1.5)
            give(holder, "NNNNNNNN")
            give(other, "AAAAAAAA")
            holding.commit()
            assert waiting.result(timeout=30) == "holder_not_found"

    assert rows(session_factory, community, "SELECT 1 FROM assemblies.proxy") == []
    with session_factory() as session:
        set_community_context(session, community)
        assert PostgresProxyCodeRepository(session).code_of(community, other) == "AAAAAAAA"
