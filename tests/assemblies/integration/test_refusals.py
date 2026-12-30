"""The reason codes of the 403 and 409 answers (B9) that no other test of the module reaches: who
has no person or no unit here, a holder another change is using, and what stays a plain text."""

from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from tests.assemblies.integration.refusals import refusal
from tests.assemblies.integration.test_convene import Headers
from tests.assemblies.integration.test_proxies import (
    code_of,
    convened_world,
    grant,
    person_of,
    revoke,
)
from tests.assemblies.integration.test_questions import base, open_question, vote, voting_world
from tests.residents.integration.support import (
    ADMIN,
    GRANTOR,
    member,
    new_community,
    new_unit,
    people,
    roles,
)

from mi_conjunto.communities.api import CommunityId, UnitId, lock_unit
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.api import PersonId, lock_person
from mi_conjunto.residents.domain.roles import GUARD
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock


def test_staff_without_a_unit_is_told_so_on_every_read(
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
    _, guard = member(session_factory, open_account, clock, community, "guard@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = roles(session, clock)
        role = use.seed_system_roles(community)[GUARD]
        use.assign(community, GRANTOR, guard, role.id, None)
    staff = auth_headers("guard@example.com")
    path = base(community, assembly)

    for read in (
        f"/communities/{community}/assemblies",
        path,
        f"{path}/questions",
        f"{path}/questions/{question}/result",
        f"{path}/questions/{question}/votes",
    ):
        assert refusal(client.get(read, headers=staff)) == (403, "may_not_read"), read


def test_the_platform_has_no_unit_to_act_for(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
) -> None:
    """Until a community has an administrator the platform acts in it, but it is nobody there."""
    community = new_community(session_factory)
    open_account("root@example.com", administrator=True)
    root = auth_headers("root@example.com")
    assembly, other = str(uuid4()), str(uuid4())

    scanned = client.post(
        f"{base(community, assembly)}/attendance",
        json={"unit_id": other, "code": "X"},
        headers=root,
    )
    voted = vote(client, root, community, assembly, other, uuid4())
    granted = grant(client, root, community, assembly, uuid4(), uuid4())
    revoked = revoke(client, root, community, assembly, other)

    assert refusal(scanned) == refusal(voted) == refusal(granted) == (403, "not_your_unit")
    assert refusal(revoked) == (403, "not_your_proxy")


def test_a_unit_loaded_after_the_opening_does_not_vote(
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
    late = new_unit(session_factory, community, "99")
    _, owner = member(session_factory, open_account, clock, community, "late@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, late, owner, ADMIN)

    refused = vote(client, auth_headers("late@example.com"), community, assembly, question, late)

    assert refusal(refused) == (403, "not_your_unit")


def test_a_holder_another_change_is_using_answers_busy(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    holder = person_of(session_factory, community, ids[1])
    code = code_of(session_factory, clock, community, ids[1])
    owner = auth_headers("o0@example.com")

    with session_factory() as holding:  # never commits: the grant gives up waiting
        set_community_context(holding, community)
        assert lock_person(holding, community, PersonId(holder))
        busy = grant(client, owner, community, assembly, ids[0], code)
    retried = grant(client, owner, community, assembly, ids[0], code)

    assert refusal(busy) == (409, "person_busy")
    assert retried.status_code == 201  # nothing was half written


def test_a_unit_another_change_is_using_answers_busy(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, assembly, ids = convened_world(
        session_factory, open_account, auth_headers, clock, client
    )
    code = code_of(session_factory, clock, community, ids[1])
    owner = auth_headers("o0@example.com")

    with session_factory() as holding:  # never commits: the grant gives up waiting
        set_community_context(holding, community)
        assert lock_unit(holding, community, UnitId(ids[0]))
        busy = grant(client, owner, community, assembly, ids[0], code)

    assert refusal(busy) == (409, "unit_busy")


def test_repeating_a_secret_vote_answers_the_same_whatever_the_option(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    """If the answer changed with the option, repeating the vote would reveal the first one."""
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    question = open_question(client, admin, community, assembly, ids, ballot="secret")
    owner = auth_headers("o0@example.com")
    first = vote(client, owner, community, assembly, question, ids[0], "yes")
    assert first.status_code == 201

    repeats = [
        vote(client, owner, community, assembly, question, ids[0], option)
        for option in ("yes", "no", "blank")
    ]

    assert [refusal(repeat) for repeat in repeats] == [(409, "already_voted")] * 3
    assert len({repeat.text for repeat in repeats}) == 1


def test_the_access_to_the_community_still_answers_a_text(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _admin, assembly, _ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )

    refused = client.post(
        f"{base(CommunityId(community), assembly)}/close", headers=auth_headers("o0@example.com")
    )

    assert refused.status_code == 403
    assert isinstance(refused.json()["detail"], str)
