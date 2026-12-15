"""The community guard seam: modules below `residents` ask for a permission by name and the
composition root wires `residents` behind it (M8.3)."""

from __future__ import annotations

from typing import Annotated
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mi_conjunto.shared.api import Caller, community_guard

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


@pytest.mark.parametrize("permission", ["units.manage", None])
def test_a_guard_is_declared_before_it_is_wired(permission: str | None) -> None:
    assert community_guard(permission).dependency is not None
