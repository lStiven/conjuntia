"""The application starts and exposes the health endpoint."""

from typing import cast

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from mi_conjunto.identity.adapters.web import IdentityServices
from mi_conjunto.identity.api import PURGE_LOGIN_ATTEMPTS, PURGE_REFRESH_TOKENS
from mi_conjunto.main import app, create_app, health
from mi_conjunto.shared.adapters.events import EventBus
from mi_conjunto.shared.adapters.job_runner import JobRunner
from mi_conjunto.shared.api import SystemClock
from mi_conjunto.shared.application.run_jobs import RunJobs

JOB_SECRET = "a-job-runner-secret-long-enough-for-the-check"
INVITATION_SECRET = "an-invitation-secret-long-enough-for-the-check"
GATEHOUSE_SECRET = "a-gatehouse-secret-long-enough-for-the-check-x"


def test_health_answers_ok() -> None:
    assert health().status == "ok"


def test_app_exposes_health() -> None:
    paths = {getattr(route, "path", None) for route in app.routes}
    assert "/health" in paths


def test_create_app_returns_a_new_app_each_time() -> None:
    assert create_app() is not create_app()


def test_the_lifespan_builds_what_the_routes_need(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "a-secret-long-enough-for-the-settings-check")
    monkeypatch.setenv("JOB_RUNNER_SECRET", JOB_SECRET)
    monkeypatch.setenv("INVITATION_SECRET", INVITATION_SECRET)
    monkeypatch.setenv("GATEHOUSE_SECRET", GATEHOUSE_SECRET)
    monkeypatch.setenv("WEB_BASE_URL", "https://app.example.com")
    application = create_app()
    with TestClient(application) as client:
        assert client.get("/health").status_code == 200
        assert isinstance(application.state.identity, IdentityServices)
        assert isinstance(application.state.clock, SystemClock)
        assert isinstance(application.state.events, EventBus)
        assert isinstance(application.state.jobs, JobRunner)
        assert application.state.gatehouse_keys.qr  # derived from GATEHOUSE_SECRET
        assert application.state.jobs.secret.get_secret_value() == JOB_SECRET
        # The login-attempt clean-up chain is kept alive by every call of the runner.
        assert {PURGE_LOGIN_ATTEMPTS, PURGE_REFRESH_TOKENS} <= set(application.state.jobs.recurring)


def test_the_app_refuses_to_start_without_a_job_runner_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JWT_SECRET", "a-secret-long-enough-for-the-settings-check")
    monkeypatch.setenv("JOB_RUNNER_SECRET", "short")
    monkeypatch.setenv("INVITATION_SECRET", INVITATION_SECRET)
    monkeypatch.setenv("GATEHOUSE_SECRET", GATEHOUSE_SECRET)
    monkeypatch.setenv("WEB_BASE_URL", "https://app.example.com")
    with pytest.raises(ValidationError, match="JOB_RUNNER_SECRET"), TestClient(create_app()):
        pass


def test_the_job_endpoint_is_mounted_but_not_in_the_public_contract() -> None:
    application = create_app()
    application.state.jobs = JobRunner(SecretStr(JOB_SECRET), cast(RunJobs, None))
    # Not entered as a context manager: no lifespan, no database. 401 proves the route exists.
    assert TestClient(application).post("/internal/jobs/run").status_code == 401
    assert "/internal/jobs/run" not in application.openapi()["paths"]


def test_the_app_refuses_to_start_with_a_short_jwt_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(ValidationError, match="JWT_SECRET"), TestClient(create_app()):
        pass


def test_the_app_refuses_to_start_when_the_job_secret_is_the_jwt_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JWT_SECRET", JOB_SECRET)
    monkeypatch.setenv("JOB_RUNNER_SECRET", JOB_SECRET)
    monkeypatch.setenv("INVITATION_SECRET", INVITATION_SECRET)
    monkeypatch.setenv("GATEHOUSE_SECRET", GATEHOUSE_SECRET)
    monkeypatch.setenv("WEB_BASE_URL", "https://app.example.com")
    with pytest.raises(ValueError, match="must differ from JWT_SECRET"), TestClient(create_app()):
        pass


def test_the_app_refuses_to_start_when_the_invitation_secret_is_another_ones(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JWT_SECRET", "a-secret-long-enough-for-the-settings-check")
    monkeypatch.setenv("JOB_RUNNER_SECRET", JOB_SECRET)
    monkeypatch.setenv("INVITATION_SECRET", JOB_SECRET)
    monkeypatch.setenv("GATEHOUSE_SECRET", GATEHOUSE_SECRET)
    monkeypatch.setenv("WEB_BASE_URL", "https://app.example.com")
    with pytest.raises(ValueError, match="INVITATION_SECRET must differ"), TestClient(create_app()):
        pass


def test_the_app_refuses_to_start_when_the_invitation_secret_is_the_jwt_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JWT_SECRET", INVITATION_SECRET)
    monkeypatch.setenv("JOB_RUNNER_SECRET", JOB_SECRET)
    monkeypatch.setenv("INVITATION_SECRET", INVITATION_SECRET)
    monkeypatch.setenv("GATEHOUSE_SECRET", GATEHOUSE_SECRET)
    monkeypatch.setenv("WEB_BASE_URL", "https://app.example.com")
    with pytest.raises(ValueError, match="INVITATION_SECRET must differ"), TestClient(create_app()):
        pass


@pytest.mark.parametrize("other", ["JWT_SECRET", "JOB_RUNNER_SECRET", "INVITATION_SECRET"])
def test_the_app_refuses_to_start_when_the_gatehouse_secret_is_another_ones(
    monkeypatch: pytest.MonkeyPatch, other: str
) -> None:
    monkeypatch.setenv("JWT_SECRET", "a-secret-long-enough-for-the-settings-check")
    monkeypatch.setenv("JOB_RUNNER_SECRET", JOB_SECRET)
    monkeypatch.setenv("INVITATION_SECRET", INVITATION_SECRET)
    monkeypatch.setenv("WEB_BASE_URL", "https://app.example.com")
    monkeypatch.setenv("GATEHOUSE_SECRET", GATEHOUSE_SECRET)
    monkeypatch.setenv(other, GATEHOUSE_SECRET)

    with pytest.raises(ValueError, match="GATEHOUSE_SECRET must differ"), TestClient(create_app()):
        pass
