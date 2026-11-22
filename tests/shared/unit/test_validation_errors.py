"""Request validation errors say where and why, never echo what was sent."""

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, SecretStr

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


def test_the_answer_matches_the_declared_model() -> None:
    response = _client().post("/login", json={"email": 3, "password": ["x"]})
    assert response.status_code == 422
    answer = UnprocessableResponse.model_validate(response.json())
    assert isinstance(answer.detail, list)
    assert {tuple(issue.loc) for issue in answer.detail} == {
        ("body", "email"),
        ("body", "password"),
    }
