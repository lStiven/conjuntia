"""Minutes against PostgreSQL (M11.6): asked for once the assembly closed, written by the queued
job, once, and read by anyone related to a unit."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from tests.assemblies.integration.refusals import refusal
from tests.assemblies.integration.test_attendance import rows
from tests.assemblies.integration.test_convene import Headers
from tests.assemblies.integration.test_questions import (
    base,
    open_question,
    step,
    vote,
    voting_world,
)

from mi_conjunto.assemblies.adapters.jobs import GenerateMinutesHandler
from mi_conjunto.assemblies.application.jobkinds import GENERATE_MINUTES
from mi_conjunto.communities.api import CommunityId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import Job, ManualClock, PermanentJobError


def run_job(
    session_factory: sessionmaker[Session],
    clock: ManualClock,
    community: CommunityId,
    payload: Mapping[str, object],
) -> None:
    with session_factory() as session:
        set_community_context(session, community)
        GenerateMinutesHandler(clock)(
            session,
            Job(
                id=uuid4(),
                community_id=community,
                kind=GENERATE_MINUTES,
                payload=payload,
                attempt=1,
            ),
        )
        session.commit()


def closed_assembly(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
    *,
    ballot: str = "open",
) -> tuple[CommunityId, dict[str, str], str, list[UUID]]:
    community, admin, assembly, ids = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    question = open_question(client, admin, community, assembly, ids, ballot=ballot)
    for n, option in enumerate(("yes", "yes", "no")):
        done = vote(
            client, auth_headers(f"o{n}@example.com"), community, assembly, question, ids[n], option
        )
        assert done.status_code == 201
    assert step(client, admin, community, assembly, question, "close").status_code == 200
    closed = client.post(f"/communities/{community}/assemblies/{assembly}/close", headers=admin)
    assert closed.status_code == 200
    return community, admin, assembly, ids


def test_minutes_are_queued_once_closed_written_by_the_job_and_read_as_a_pdf(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, _ = closed_assembly(
        client, session_factory, open_account, auth_headers, clock
    )
    path = f"{base(community, assembly)}/minutes"
    resident = auth_headers("o0@example.com")
    assert client.post(path, headers=resident).status_code == 403
    assert client.get(path, headers=admin).status_code == 404  # nothing written yet

    asked = client.post(path, headers=admin)
    assert asked.status_code == 202 and asked.json() == {"ready": False}
    jobs = rows(
        session_factory,
        community,
        "SELECT kind, payload FROM shared.job WHERE kind = 'assemblies.generate_minutes'",
    )
    assert [(j.kind, j.payload["assembly_id"]) for j in jobs] == [(GENERATE_MINUTES, assembly)]

    run_job(session_factory, clock, community, {"assembly_id": assembly})
    assert client.get(path, headers=resident).status_code == 403  # it prints each unit's vote
    pdf = client.get(path, headers=admin)
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF-")
    stored = rows(session_factory, community, "SELECT sha256 FROM assemblies.minutes")
    assert len(stored) == 1 and pdf.headers["etag"] == f'"{stored[0].sha256}"'

    again = client.post(path, headers=admin)
    assert again.status_code == 200 and again.json() == {"ready": True}


def test_the_job_is_safe_to_repeat_and_two_at_once_write_one_set_of_minutes(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _, assembly, _ = closed_assembly(
        client, session_factory, open_account, auth_headers, clock, ballot="secret"
    )
    start = Barrier(4)

    def work(_: int) -> str:
        start.wait()
        run_job(session_factory, clock, community, {"assembly_id": assembly})
        return "done"

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(work, range(4))) == ["done"] * 4
    stored = rows(session_factory, community, "SELECT id FROM assemblies.minutes")
    assert len(stored) == 1


def test_minutes_are_refused_while_the_assembly_is_still_open(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, _ = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    refused = client.post(f"{base(community, assembly)}/minutes", headers=admin)
    assert refusal(refused) == (409, "assembly_not_closed")


def test_a_job_for_an_open_or_missing_assembly_or_a_bad_payload_fails_for_good(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, _, assembly, _ = voting_world(
        client, session_factory, open_account, auth_headers, clock
    )
    for payload in ({"assembly_id": assembly}, {"assembly_id": str(uuid4())}, {}, {"x": 1}):
        with pytest.raises(PermanentJobError):
            run_job(session_factory, clock, community, payload)
    assert rows(session_factory, community, "SELECT 1 FROM assemblies.minutes") == []


def test_minutes_of_an_unknown_assembly_are_a_404(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin, assembly, _ = closed_assembly(
        client, session_factory, open_account, auth_headers, clock
    )
    path = f"{base(community, assembly)}/minutes"
    assert client.post(path, headers=admin).status_code == 202
    run_job(session_factory, clock, community, {"assembly_id": assembly})
    missing = f"{base(community, str(uuid4()))}/minutes"
    assert client.get(missing, headers=admin).status_code == 404
    assert client.post(missing, headers=admin).status_code == 404
