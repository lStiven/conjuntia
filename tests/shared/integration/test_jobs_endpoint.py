"""`POST /internal/jobs/run`: its own secret, only counts in the answer."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from mi_conjunto.shared.adapters.job_queue import Job
from mi_conjunto.shared.adapters.job_runner import JobRunner
from mi_conjunto.shared.application.run_jobs import RunJobs

SECRET = "cron-secret-that-is-long-enough-for-the-check"


@pytest.fixture
def jobs_client(client: TestClient, make_runner: Callable[..., RunJobs]) -> TestClient:
    def reads_payload(_: object, job: Job) -> None:
        if job.payload.get("fail"):
            raise ConnectionError

    runner = make_runner({"probe": reads_payload})
    cast(FastAPI, client.app).state.jobs = JobRunner(SecretStr(SECRET), runner)
    return client


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer wrong"}, {"Authorization": SECRET}],
    ids=["missing", "wrong", "not-bearer"],
)
def test_without_the_secret_nothing_runs(
    jobs_client: TestClient, enqueue: Callable[..., UUID], headers: dict[str, str]
) -> None:
    enqueue(uuid4())
    response = jobs_client.post("/internal/jobs/run", headers=headers)
    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}
    ok = jobs_client.post("/internal/jobs/run", headers={"Authorization": f"Bearer {SECRET}"})
    assert ok.json()["processed"] == 1  # the job was still there


def test_a_users_token_is_not_the_secret(
    jobs_client: TestClient,
    open_account: Callable[..., UUID],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account(administrator=True)
    assert jobs_client.post("/internal/jobs/run", headers=auth_headers()).status_code == 401


def test_the_answer_is_only_counts(jobs_client: TestClient, enqueue: Callable[..., UUID]) -> None:
    community = uuid4()
    enqueue(community)
    enqueue(community, payload={"fail": True})
    response = jobs_client.post("/internal/jobs/run", headers={"Authorization": f"Bearer {SECRET}"})
    assert response.status_code == 200
    assert response.json() == {"processed": 2, "failed": 1, "remaining": 0}
