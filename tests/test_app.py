"""The application starts and exposes the health endpoint."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from mi_conjunto.identity.adapters.web import IdentityServices
from mi_conjunto.main import app, create_app, health
from mi_conjunto.shared.api import SystemClock


def test_health_answers_ok() -> None:
    assert health().status == "ok"


def test_app_exposes_health() -> None:
    paths = {getattr(route, "path", None) for route in app.routes}
    assert "/health" in paths


def test_create_app_returns_a_new_app_each_time() -> None:
    assert create_app() is not create_app()


def test_the_lifespan_builds_what_the_routes_need(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "a-secret-long-enough-for-the-settings-check")
    application = create_app()
    with TestClient(application) as client:
        assert client.get("/health").status_code == 200
        assert isinstance(application.state.identity, IdentityServices)
        assert isinstance(application.state.clock, SystemClock)


def test_the_app_refuses_to_start_with_a_short_jwt_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(ValidationError, match="JWT_SECRET"), TestClient(create_app()):
        pass
