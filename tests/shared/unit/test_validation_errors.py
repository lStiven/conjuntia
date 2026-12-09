"""Request validation errors say where and why, never echo what was sent."""

import psycopg
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, SecretStr
from sqlalchemy.exc import DataError

from mi_conjunto.shared.adapters.web import ValidationIssue
from mi_conjunto.shared.api import UnprocessableResponse, install_validation_errors


class Login(BaseModel):
    email: str
    password: SecretStr


def _client() -> TestClient:
    app = FastAPI()
    install_validation_errors(app)

    @app.post("/login")
    def login(body: Login) -> None:
        del body

    return TestClient(app)


def test_a_rejected_body_is_not_echoed() -> None:
    response = _client().post("/login", json={"password": "a secret password"})
    assert response.status_code == 422
    assert "a secret password" not in response.text
    assert response.json() == {
        "detail": [{"loc": ["body", "email"], "msg": "Field required", "type": "missing"}]
    }


def _raising(error: Exception) -> TestClient:
    app = FastAPI()
    install_validation_errors(app)

    @app.post("/save")
    def save() -> None:
        raise error

    return TestClient(app, raise_server_exceptions=False)


NUL = psycopg.DataError("PostgreSQL text fields cannot contain NUL (0x00) bytes")


def test_a_nul_character_refused_by_the_driver_is_422_in_the_declared_shape() -> None:
    response = _raising(DataError("INSERT ...", None, NUL)).post("/save")

    assert response.status_code == 422
    answer = UnprocessableResponse.model_validate(response.json())
    assert answer.detail == [
        ValidationIssue(
            loc=["body"], msg="Text must not contain a NUL character", type="nul_character"
        )
    ]


def test_any_other_data_error_is_still_a_500() -> None:
    from_the_server = psycopg.errors.InvalidTextRepresentation("invalid input syntax")
    other_client_side = psycopg.DataError("some other client-side problem")

    for orig in (from_the_server, other_client_side):
        response = _raising(DataError("INSERT ...", None, orig)).post("/save")
        assert response.status_code == 500, orig


def test_the_answer_matches_the_declared_model() -> None:
    response = _client().post("/login", json={"email": 3, "password": ["x"]})
    assert response.status_code == 422
    answer = UnprocessableResponse.model_validate(response.json())
    assert isinstance(answer.detail, list)
    assert {tuple(issue.loc) for issue in answer.detail} == {
        ("body", "email"),
        ("body", "password"),
    }
