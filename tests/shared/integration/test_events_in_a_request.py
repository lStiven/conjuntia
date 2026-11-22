"""`Events` binds the publisher to the request's session: reactions commit or roll back with it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from mi_conjunto.shared.adapters.events import EventBus
from mi_conjunto.shared.adapters.job_queue import PostgresJobQueue, enqueue_job
from mi_conjunto.shared.api import CommunityContext, DbSession, Events, ManualClock


@dataclass(frozen=True)
class SomethingHappened:
    community_id: UUID


@pytest.fixture
def events_client(client: TestClient, clock: ManualClock) -> TestClient:
    app = cast(FastAPI, client.app)
    bus: EventBus = app.state.events

    def enqueue_follow_up(session: Session, event: SomethingHappened) -> None:
        enqueue_job(
            session, community_id=event.community_id, kind="follow-up", payload={}, now=clock.now()
        )

    bus.subscribe(SomethingHappened, enqueue_follow_up)

    def fact(
        community_id: CommunityContext, session: DbSession, events: Events, fail: bool
    ) -> None:
        events.publish(SomethingHappened(community_id))
        if fail:
            raise HTTPException(409, "rejected after publishing")
        session.commit()

    app.add_api_route("/test-only/communities/{community_id}/fact", fact, methods=["POST"])
    return client


@pytest.mark.parametrize(("fail", "status", "jobs"), [(False, 200, 1), (True, 409, 0)])
def test_a_reactions_job_lives_and_dies_with_the_fact(
    events_client: TestClient,
    worker_engine: Engine,
    clock: ManualClock,
    fail: bool,
    status: int,
    jobs: int,
) -> None:
    response = events_client.post(
        f"/test-only/communities/{uuid4()}/fact", params={"fail": str(fail).lower()}
    )
    assert response.status_code == status
    assert PostgresJobQueue(worker_engine).remaining(clock.now()) == jobs
