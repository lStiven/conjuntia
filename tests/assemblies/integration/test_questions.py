"""Questions and votes against PostgreSQL (M11.4): quorum at the start, one question open at a
time, one vote per unit, open and secret ballots, who may vote, and the `(C)` races (a triple
vote, a retried vote, a vote against the closing, a stampede)."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.assemblies.integration.test_attendance import rows
from tests.assemblies.integration.test_convene import Headers, community_with_admin
from tests.assemblies.integration.test_opening import open_it, opened_ready, units
from tests.assemblies.integration.test_proxies import grant, person_of
from tests.residents.integration.support import ADMIN, member, people

from mi_conjunto.assemblies.adapters.postgres_repositories import (
    PostgresProxyRepository,
    PostgresQuestionRepository,
    PostgresVoteRepository,
    ResidentsOwners,
)
from mi_conjunto.assemblies.application.questions import Questions
from mi_conjunto.assemblies.application.voting import Voting
from mi_conjunto.assemblies.domain.question import QuestionId
from mi_conjunto.assemblies.domain.vote import VoteOption, VoteRefused
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

World = tuple[CommunityId, dict[str, str], str, list[UUID]]


def base(community: CommunityId, assembly: str) -> str:
    return f"/communities/{community}/assemblies/{assembly}"


def voting_world(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
    *,
    owing: int | None = None,
    proxy: tuple[int, int] | None = None,
    co_owner_of: int | None = None,
) -> World:
    """An open assembly of four units (25 % each) owned by o0..o3. `owing`: that unit has an
    outstanding item at the deadline. `proxy`: (unit, holder's unit) granted before it opens.
    `co_owner_of`: a second owner, co@example.com, of that unit."""
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ids = units(session_factory, open_account, clock, community)
    if owing is not None:
        item = client.post(
            f"/communities/{community}/account-status/units/{ids[owing]}/items",
            json={"kind": "fine", "reason": "Multa"},
            headers=admin,
        )
        assert item.status_code == 201, item.text
        clock.advance(timedelta(minutes=1))
    if co_owner_of is not None:
        _, co_owner = member(session_factory, open_account, clock, community, "co@example.com")
        with session_factory.begin() as session:
            set_community_context(session, community)
            people(session, clock).register_owner(
                community, UnitId(ids[co_owner_of]), co_owner, ADMIN
            )
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)
    if proxy is not None:
        unit, holder_unit = proxy
        made = grant(
            client,
            auth_headers(f"o{unit}@example.com"),
            community,
            assembly,
            ids[unit],
            person_of(session_factory, community, ids[holder_unit]),
        )
        assert made.status_code == 201, made.text
    assert open_it(client, admin, community, assembly, 4).status_code == 200
    return community, admin, assembly, ids


def attend(
    client: TestClient, admin: dict[str, str], community: CommunityId, assembly: str, unit: UUID
) -> None:
    done = client.post(
        f"{base(community, assembly)}/attendance/manual",
        json={"unit_id": str(unit)},
        headers=admin,
    )
    assert done.status_code in (200, 201), done.text  # 200: the unit was already registered


def draft(
    client: TestClient,
    admin: dict[str, str],
    community: CommunityId,
    assembly: str,
    *,
    ballot: str = "open",
    majority: str = "simple",
    text_: str = "¿Aprueba el presupuesto 2027?",
) -> str:
    made = client.post(
        f"{base(community, assembly)}/questions",
        json={"text": text_, "majority": majority, "ballot": ballot},
        headers=admin,
    )
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


def step(
    client: TestClient,
    admin: dict[str, str],
    community: CommunityId,
    assembly: str,
    question: str,
    what: str,
) -> Any:
    return client.post(f"{base(community, assembly)}/questions/{question}/{what}", headers=admin)


def vote(
    client: TestClient,
    who: dict[str, str],
    community: CommunityId,
    assembly: str,
    question: str,
    unit: UUID,
    option: str = "yes",
) -> Any:
    return client.post(
        f"{base(community, assembly)}/questions/{question}/vote",
        json={"unit_id": str(unit), "option": option},
        headers=who,
    )


def open_question(
    client: TestClient,
    admin: dict[str, str],
    community: CommunityId,
    assembly: str,
    ids: list[UUID],
    *,
    present: int = 3,
    ballot: str = "open",
) -> str:
    for unit in ids[:present]:
        attend(client, admin, community, assembly, unit)
    question = draft(client, admin, community, assembly, ballot=ballot)
    assert step(client, admin, community, assembly, question, "open").status_code == 200
    return question


def count(session_factory: sessionmaker[Session], community: CommunityId, table: str) -> int:
    return len(rows(session_factory, community, f"SELECT 1 FROM assemblies.{table}"))


def test_questions_are_numbered_in_order_and_read_by_residents(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, _ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    first = draft(client, admin, community, assembly, text_="  Primera   pregunta ")
    second = draft(client, admin, community, assembly, text_="Segunda")

    listed = client.get(
        f"{base(community, assembly)}/questions", headers=auth_headers("o2@example.com")
    )

    assert [(q["id"], q["position"], q["status"]) for q in listed.json()] == [
        (first, 1, "draft"),
        (second, 2, "draft"),
    ]
    assert listed.json()[0]["text"] == "Primera pregunta"  # spaces tidied


def test_only_the_convener_drafts_opens_and_closes(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, _ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    resident = auth_headers("o0@example.com")
    body = {"text": "¿Sí?", "majority": "simple", "ballot": "open"}
    question = draft(client, admin, community, assembly)

    drafted = client.post(f"{base(community, assembly)}/questions", json=body, headers=resident)
    opened = step(client, resident, community, assembly, question, "open")
    closed = step(client, resident, community, assembly, question, "close")
    invalid = client.post(
        f"{base(community, assembly)}/questions",
        json={**body, "majority": "unanimous"},
        headers=admin,
    )

    assert drafted.status_code == opened.status_code == closed.status_code == 403
    assert invalid.status_code == 422


def test_a_question_opens_only_with_more_than_half_of_the_coefficients_present(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    question = draft(client, admin, community, assembly)
    attend(client, admin, community, assembly, ids[0])
    attend(client, admin, community, assembly, ids[1])  # exactly half: not enough

    exactly_half = step(client, admin, community, assembly, question, "open")
    attend(client, admin, community, assembly, ids[2])
    more_than_half = step(client, admin, community, assembly, question, "open")

    assert exactly_half.status_code == 409 and "No quorum" in exactly_half.json()["detail"]
    assert more_than_half.status_code == 200, more_than_half.text
    body = more_than_half.json()
    assert body["status"] == "open" and Decimal(body["quorum_coefficient"]) == Decimal("75")


def test_a_unit_counts_once_and_a_unit_with_outstanding_items_still_counts_for_quorum(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock, owing=2
    )
    question = draft(client, admin, community, assembly)
    for unit in ids[:3]:  # the third owes: present, counted for quorum, may not vote
        attend(client, admin, community, assembly, unit)
    attend(client, admin, community, assembly, ids[0])  # a repeat entry changes nothing

    opened = step(client, admin, community, assembly, question, "open")
    owing_votes = vote(
        client, auth_headers("o2@example.com"), community, assembly, question, ids[2]
    )
    clean_votes = vote(
        client, auth_headers("o0@example.com"), community, assembly, question, ids[0]
    )

    assert opened.status_code == 200 and Decimal(opened.json()["quorum_coefficient"]) == 75
    assert owing_votes.status_code == 403 and "outstanding" in owing_votes.json()["detail"]
    assert clean_votes.status_code == 201


def test_a_question_needs_an_open_assembly_and_one_is_open_at_a_time(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    first = open_question(client, admin, community, assembly, ids)
    second = draft(client, admin, community, assembly, text_="Otra")

    while_open = step(client, admin, community, assembly, second, "open")
    again = step(client, admin, community, assembly, first, "open")
    closed = step(client, admin, community, assembly, first, "close")
    closed_twice = step(client, admin, community, assembly, first, "close")
    next_one = step(client, admin, community, assembly, second, "open")

    assert while_open.status_code == again.status_code == 409
    assert closed.status_code == 200 and closed.json()["closed_at"] is not None
    assert closed_twice.status_code == 409
    assert next_one.status_code == 200


def test_a_question_cannot_open_before_the_assembly_does(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    units(session_factory, open_account, clock, community)
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)
    question = draft(client, admin, community, assembly)  # a draft is allowed beforehand

    early = step(client, admin, community, assembly, question, "open")

    assert early.status_code == 409 and "not open" in early.json()["detail"]


def test_a_vote_is_recorded_once_and_a_retry_answers_the_same(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    question = open_question(client, admin, community, assembly, ids)
    owner = auth_headers("o0@example.com")

    first = vote(client, owner, community, assembly, question, ids[0], "yes")
    retry = vote(client, owner, community, assembly, question, ids[0], "yes")
    changed = vote(client, owner, community, assembly, question, ids[0], "no")

    assert first.status_code == 201 and first.json()["option"] == "yes"
    assert retry.status_code == 200 and retry.json()["option"] == "yes"
    assert changed.status_code == 409 and "differently" in changed.json()["detail"]
    stored = rows(session_factory, community, "SELECT option FROM assemblies.vote")
    assert [row.option for row in stored] == ["yes"]


def test_only_an_owner_or_the_proxy_holder_votes_and_only_a_unit_that_is_present(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock, proxy=(0, 1)
    )
    question = open_question(client, admin, community, assembly, ids)  # units 0..2 are present

    neighbour = vote(client, auth_headers("o2@example.com"), community, assembly, question, ids[0])
    convener = vote(client, admin, community, assembly, question, ids[0])
    absent_owner = vote(
        client, auth_headers("o3@example.com"), community, assembly, question, ids[3]
    )
    holder = vote(client, auth_headers("o1@example.com"), community, assembly, question, ids[0])
    owner_after = vote(
        client, auth_headers("o0@example.com"), community, assembly, question, ids[0], "yes"
    )

    assert neighbour.status_code == convener.status_code == 403
    assert absent_owner.status_code == 403 and "attendance" in absent_owner.json()["detail"]
    assert holder.status_code == 201  # the holder votes for the unit they represent
    assert owner_after.status_code == 200  # the owner's identical vote is the same one
    stored = rows(session_factory, community, "SELECT representative_person FROM assemblies.vote")
    assert len(stored) == 1


def test_a_proxy_stops_counting_when_its_grantor_stops_being_the_owner(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock, proxy=(0, 1)
    )
    question = open_question(client, admin, community, assembly, ids)
    clock.advance(timedelta(minutes=1))
    with session_factory.begin() as session:  # the reaction has not run: the check must hold alone
        set_community_context(session, community)
        session.execute(
            text(
                "UPDATE residents.person_unit SET valid_until = :now "
                "WHERE unit_id = :unit AND kind = 'owner'"
            ),
            {"now": clock.now(), "unit": ids[0]},
        )
    clock.advance(timedelta(minutes=1))

    holder = vote(client, auth_headers("o1@example.com"), community, assembly, question, ids[0])

    assert holder.status_code == 403
    assert count(session_factory, community, "vote") == 0


def test_a_vote_on_a_question_that_is_not_open_is_refused(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    for unit in ids[:3]:
        attend(client, admin, community, assembly, unit)
    question = draft(client, admin, community, assembly)
    owner = auth_headers("o0@example.com")

    before = vote(client, owner, community, assembly, question, ids[0])
    step(client, admin, community, assembly, question, "open")
    during = vote(client, owner, community, assembly, question, ids[0])
    step(client, admin, community, assembly, question, "close")
    after = vote(client, auth_headers("o1@example.com"), community, assembly, question, ids[1])
    retry_after = vote(client, owner, community, assembly, question, ids[0])  # an old vote's retry

    assert before.status_code == after.status_code == 409
    assert during.status_code == 201
    assert retry_after.status_code == 200  # it was recorded: the retry is still the same answer
    assert count(session_factory, community, "vote") == 1


def test_a_secret_ballot_keeps_who_voted_and_the_totals_but_never_who_chose_what(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    question = open_question(client, admin, community, assembly, ids, ballot="secret")

    yes = vote(client, auth_headers("o0@example.com"), community, assembly, question, ids[0], "yes")
    no = vote(client, auth_headers("o1@example.com"), community, assembly, question, ids[1], "no")
    yes_too = vote(
        client, auth_headers("o2@example.com"), community, assembly, question, ids[2], "yes"
    )
    again = vote(
        client, auth_headers("o0@example.com"), community, assembly, question, ids[0], "yes"
    )

    assert (yes.status_code, no.status_code, yes_too.status_code) == (201, 201, 201)
    assert yes.json()["option"] is None  # never given back
    assert again.status_code == 409 and "secret" in again.json()["detail"]
    assert count(session_factory, community, "vote") == 0  # nothing links a unit to an option
    assert count(session_factory, community, "participation") == 3
    tally = {
        row.option: (row.votes, row.coefficient)
        for row in rows(
            session_factory, community, "SELECT option, votes, coefficient FROM assemblies.tally"
        )
    }
    assert tally == {"yes": (2, Decimal("50")), "no": (1, Decimal("25"))}
    columns = {
        row.column_name
        for row in rows(
            session_factory,
            community,
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'assemblies' AND table_name IN ('participation', 'tally')",
        )
    }
    assert not columns & {"created_at", "voted_at", "arrived_at", "at"}  # nothing orders the two


def test_questions_and_votes_of_another_community_are_a_404(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    question = open_question(client, admin, community, assembly, ids)
    other, other_admin = community_with_admin(
        session_factory, open_account, clock, auth_headers, "900123457-5", "other@example.com"
    )

    listed = client.get(f"{base(other, assembly)}/questions", headers=other_admin)
    opened = step(client, other_admin, other, assembly, question, "open")
    voted = vote(client, other_admin, other, assembly, question, ids[0])
    wrong_assembly = step(client, admin, community, str(uuid4()), question, "close")

    assert listed.status_code == opened.status_code == voted.status_code == 404
    assert wrong_assembly.status_code == 404  # a question is only found under its own assembly


def test_the_application_role_never_rewrites_or_deletes_votes_or_tallies(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    import pytest
    from sqlalchemy.exc import ProgrammingError

    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    open_ = open_question(client, admin, community, assembly, ids)
    secret_voter = auth_headers("o0@example.com")
    assert vote(client, secret_voter, community, assembly, open_, ids[0]).status_code == 201

    for statement in (
        "UPDATE assemblies.vote SET option = 'no'",
        "DELETE FROM assemblies.vote",
        "DELETE FROM assemblies.participation",
        "UPDATE assemblies.participation SET unit_id = gen_random_uuid()",
        "DELETE FROM assemblies.tally",
        "UPDATE assemblies.tally SET option = 'no'",
        "UPDATE assemblies.question SET text = 'otra'",
        "DELETE FROM assemblies.question",
    ):
        with pytest.raises(ProgrammingError), session_factory.begin() as session:
            set_community_context(session, community)
            session.execute(text(statement))


def _voting(session: Session, clock: ManualClock) -> Voting:
    return Voting(
        PostgresQuestionRepository(session),
        PostgresVoteRepository(session),
        PostgresProxyRepository(session),
        ResidentsOwners(session),
        clock,
    )


def test_both_owners_and_the_proxy_holder_voting_at_once_leave_one_vote(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    """(C) The two owners of one unit and its proxy holder each vote a different option in the
    same instant: the primary key of the vote decides, one is recorded and two are refused."""
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock, proxy=(0, 1), co_owner_of=0
    )
    question = open_question(client, admin, community, assembly, ids)
    first = person_of(session_factory, community, ids[0])
    holder = person_of(session_factory, community, ids[1])
    with session_factory() as session:
        set_community_context(session, community)
        co_owner = UUID(
            str(
                session.scalar(
                    text(
                        "SELECT person_id FROM residents.person_unit "
                        "WHERE unit_id = :unit AND kind = 'owner' AND person_id <> :first"
                    ),
                    {"unit": ids[0], "first": first},
                )
            )
        )
    voters = [(first, VoteOption.YES), (co_owner, VoteOption.NO), (holder, VoteOption.BLANK)]
    start = Barrier(3)

    def cast(n: int) -> str:
        person, option = voters[n]
        with session_factory() as session:
            set_community_context(session, community)
            voting = _voting(session, clock)
            start.wait()
            try:
                voting.cast(
                    community,
                    QuestionId(UUID(question)),
                    unit_id=UnitId(ids[0]),
                    person_id=person,
                    option=option,
                )
            except VoteRefused as refused:
                session.rollback()
                return type(refused).__name__
            session.commit()
            return "recorded"

    with ThreadPoolExecutor(max_workers=3) as pool:
        outcomes = sorted(pool.map(cast, range(3)))

    assert outcomes == ["DifferentVote", "DifferentVote", "recorded"]
    assert count(session_factory, community, "vote") == 1


def test_one_vote_retried_three_times_at_once_is_one_vote_and_three_same_answers(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    """(C) A client that retries while the first request is still in flight."""
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    question = open_question(client, admin, community, assembly, ids)
    owner = person_of(session_factory, community, ids[0])
    start = Barrier(3)

    def cast(_: int) -> bool:
        with session_factory() as session:
            set_community_context(session, community)
            voting = _voting(session, clock)
            start.wait()
            done = voting.cast(
                community,
                QuestionId(UUID(question)),
                unit_id=UnitId(ids[0]),
                person_id=owner,
                option=VoteOption.YES,
            )
            session.commit()
            return done.created

    with ThreadPoolExecutor(max_workers=3) as pool:
        created = sorted(pool.map(cast, range(3)))

    assert created == [False, False, True]
    assert count(session_factory, community, "vote") == 1


def test_votes_racing_the_closing_are_each_recorded_before_it_or_refused_after_it(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    """(C) Closing waits for the votes in flight (they hold a share lock on the question) and a
    vote that comes after finds it closed: what is stored is exactly what was answered 201."""
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    question = open_question(client, admin, community, assembly, ids, present=4)
    owners = [person_of(session_factory, community, ids[n]) for n in range(4)]
    start = Barrier(5)

    def cast(n: int) -> str:
        with session_factory() as session:
            set_community_context(session, community)
            voting = _voting(session, clock)
            start.wait()
            try:
                voting.cast(
                    community,
                    QuestionId(UUID(question)),
                    unit_id=UnitId(ids[n]),
                    person_id=owners[n],
                    option=VoteOption.YES,
                )
            except VoteRefused as refused:
                session.rollback()
                return type(refused).__name__
            session.commit()
            return "recorded"

    def close() -> str:
        with session_factory() as session:
            set_community_context(session, community)
            questions = Questions(_assemblies(session), PostgresQuestionRepository(session), clock)
            start.wait()
            questions.close(community, QuestionId(UUID(question)))
            session.commit()
            return "closed"

    with ThreadPoolExecutor(max_workers=5) as pool:
        closing = pool.submit(close)
        outcomes = list(pool.map(cast, range(4)))
        assert closing.result() == "closed"

    recorded = outcomes.count("recorded")
    assert set(outcomes) <= {"recorded", "QuestionClosed"}
    assert count(session_factory, community, "vote") == recorded
    late = vote(client, auth_headers("o0@example.com"), community, assembly, question, ids[0])
    if outcomes[0] != "recorded":  # one that came after the closing stays refused
        assert late.status_code == 409


def _assemblies(session: Session) -> Any:
    from mi_conjunto.assemblies.adapters.postgres_repositories import PostgresAssemblyRepository

    return PostgresAssemblyRepository(session)


def test_a_stampede_of_twelve_hundred_units_counts_exactly_what_it_stored(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    """(C) 1,200 units vote on a secret ballot at the same moment from many connections: the
    tally and the participations agree to the unit and to the coefficient. The units are
    written directly: the race is in the votes, not in loading a community."""
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    question = open_question(client, admin, community, assembly, ids, ballot="secret")
    total = 1200
    with session_factory.begin() as session:
        set_community_context(session, community)
        assembly_id = UUID(assembly)
        session.execute(
            text(
                "INSERT INTO assemblies.assembly_unit "
                "(community_id, assembly_id, unit_id, coefficient, may_vote) "
                "SELECT :community, :assembly, gen_random_uuid(), 0.05, true "
                "FROM generate_series(1, :total)"
            ),
            {"community": community, "assembly": assembly_id, "total": total},
        )
        session.execute(
            text(
                "INSERT INTO assemblies.attendance "
                "(id, community_id, assembly_id, unit_id, method, registered_by, arrived_at) "
                "SELECT gen_random_uuid(), community_id, assembly_id, unit_id, 'manual', "
                "gen_random_uuid(), now() FROM assemblies.assembly_unit "
                "WHERE assembly_id = :assembly AND coefficient = 0.05"
            ),
            {"assembly": assembly_id},
        )
        stampede = [
            UnitId(unit)
            for unit in session.scalars(
                text(
                    "SELECT unit_id FROM assemblies.assembly_unit "
                    "WHERE assembly_id = :assembly AND coefficient = 0.05"
                ),
                {"assembly": assembly_id},
            )
        ]
    assert len(stampede) == total

    def cast(args: tuple[int, UnitId]) -> bool:
        n, unit = args
        with session_factory() as session:
            set_community_context(session, community)
            question_row = PostgresQuestionRepository(session).get(
                community, QuestionId(UUID(question))
            )
            assert question_row is not None
            written = PostgresVoteRepository(session).cast(
                community,
                question_row,
                unit,
                uuid4(),
                VoteOption.YES if n % 3 else VoteOption.NO,
            )
            session.commit()
            return written

    with ThreadPoolExecutor(max_workers=16) as pool:
        written = list(pool.map(cast, enumerate(stampede)))

    assert all(written)
    tally = {
        row.option: (row.votes, row.coefficient)
        for row in rows(
            session_factory, community, "SELECT option, votes, coefficient FROM assemblies.tally"
        )
    }
    assert sum(votes for votes, _ in tally.values()) == total
    assert sum(coefficient for _, coefficient in tally.values()) == Decimal("0.05") * total
    assert count(session_factory, community, "participation") == total
