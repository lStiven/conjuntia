"""The community guard seam: modules below `residents` ask for a permission by name and the
composition root wires `residents` behind it (M8.3)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID, uuid4

import pytest
from fastapi import Depends, FastAPI, Path
from fastapi.testclient import TestClient

from mi_conjunto.shared.api import Caller, community_guard, wire_guards

ACCOUNT = uuid4()


def build() -> FastAPI:
    app = FastAPI()

    @app.get("/communities/{community_id}/things")
    def things(caller: Annotated[Caller, community_guard("units.manage")]) -> dict[str, str]:
        return {"account": str(caller.account_id), "platform": str(caller.is_platform)}

    @app.get("/communities/{community_id}/anyone")
    def anyone(caller: Annotated[Caller, community_guard(None)]) -> dict[str, str]:
        return {"community": str(caller.community_id), "platform": str(caller.is_platform)}

    return app


def test_an_unwired_guard_fails_closed_instead_of_letting_anyone_in() -> None:
    with TestClient(build(), raise_server_exceptions=False) as client:
        assert client.get(f"/communities/{uuid4()}/things").status_code == 500


def test_a_wired_guard_hands_the_route_who_is_calling() -> None:
    app = build()
    asked: list[str | None] = []

    def factory(permission: str | None):  # type: ignore[no-untyped-def]  # a test double
        asked.append(permission)

        def resolve(community_id: Annotated[UUID, Path()]) -> Caller:
            return Caller(ACCOUNT, community_id, is_platform=permission is None)

        return resolve

    wire_guards(app, factory)

    with TestClient(app) as client:
        community = uuid4()
        assert client.get(f"/communities/{community}/things").json() == {
            "account": str(ACCOUNT),
            "platform": "False",
        }
        # The fake marks the `None` guard as platform: only `/anyone` can answer True.
        assert client.get(f"/communities/{community}/anyone").json() == {
            "community": str(community),
            "platform": "True",
        }
    assert {"", "units.manage"} <= {p or "" for p in asked}


def test_the_same_permission_shares_one_guard_and_the_path_parameter_is_in_the_contract() -> None:
    first, second = community_guard("units.manage"), community_guard("units.manage")
    assert isinstance(first, type(Depends(lambda: None)))
    assert first.dependency is second.dependency
    schema = build().openapi()["paths"]["/communities/{community_id}/things"]["get"]
    assert [p["name"] for p in schema["parameters"]] == ["community_id"]


@pytest.mark.parametrize("permission", ["units.manage", None])
def test_a_guard_is_declared_before_it_is_wired(permission: str | None) -> None:
    assert community_guard(permission).dependency is not None
