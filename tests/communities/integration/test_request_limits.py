"""M8.4 over HTTP: the real app refuses an oversized body before anything reads it."""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from mi_conjunto.communities.application.load_units import MAX_UNIT_ROWS
from mi_conjunto.identity.domain.account import AccountId

from .test_units_routes import CSV, GOOD, HEADER, community

MIB = 1_048_576


@pytest.fixture
def admin(
    open_account: Callable[..., AccountId], auth_headers: Callable[..., dict[str, str]]
) -> dict[str, str]:
    open_account(administrator=True)
    return auth_headers()


def test_a_json_body_over_one_mib_is_refused_even_without_credentials(
    client: TestClient,
) -> None:
    body = b'{"email": "a@example.com", "password": "' + b"x" * MIB + b'"}'
    response = client.post(
        "/identity/token", content=body, headers={"content-type": "application/json"}
    )
    assert response.status_code == 413
    assert response.json() == {"detail": "Request body too large"}


def test_a_streamed_json_body_with_no_length_is_counted_too(client: TestClient) -> None:
    def chunks() -> Iterator[bytes]:
        for _ in range(3):
            yield b"x" * (MIB // 2)

    response = client.post(
        "/identity/token", content=chunks(), headers={"content-type": "application/json"}
    )
    assert response.status_code == 413


def test_the_units_csv_has_its_own_larger_limit(client: TestClient, admin: dict[str, str]) -> None:
    a = community(client, admin, "900123456-8")
    url = f"/communities/{a}/units"
    # Over the JSON limit, under the CSV's (but over the row limit's reach): reaches the route.
    padded = GOOD + "#" * (MIB + 10)
    reached = client.post(url, content=padded, headers={**admin, **CSV})
    assert reached.status_code == 422  # a line over 1,000 characters: the route's own answer
    too_big = client.post(url, content=HEADER + "A," + "9" * (2 * MIB), headers={**admin, **CSV})
    assert too_big.status_code == 413
    assert (
        client.patch(url, content=b"x" * (2 * MIB + 1), headers={**admin, **CSV}).status_code == 413
    )


def test_a_file_over_the_row_limit_is_refused_and_creates_nothing(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    rows = "".join(f"A,{i},0.001\n" for i in range(MAX_UNIT_ROWS + 1))
    response = client.post(
        f"/communities/{a}/units", content=HEADER + rows, headers={**admin, **CSV}
    )
    assert response.status_code == 413
    assert client.get(f"/communities/{a}/units", headers=admin).json() == []
    fits = "".join(f"A,{i},0.001\n" for i in range(MAX_UNIT_ROWS))
    ok = client.post(f"/communities/{a}/units", content=HEADER + fits, headers={**admin, **CSV})
    assert (ok.status_code, ok.json()["units_created"]) == (201, MAX_UNIT_ROWS)


def test_a_chunked_csv_over_the_limit_is_refused_inside_the_route_and_cleans_up(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")

    def chunks() -> Iterator[bytes]:
        yield HEADER.encode()
        for _ in range(3):  # no Content-Length: only the count can catch it
            yield b"A,1," + b"0" * (MIB - 5) + b"\n"

    url = f"/communities/{a}/units"
    refused = client.post(url, content=chunks(), headers={**admin, **CSV})
    assert refused.status_code == 413
    # The session and the community context were released: the next request is served.
    assert client.get(url, headers=admin).status_code == 200
    assert client.post(url, content=GOOD, headers={**admin, **CSV}).status_code == 201
