"""Routes of residents live under a community: the current community arrives in the path."""

import pytest
from fastapi import APIRouter
from fastapi.routing import APIRoute

from mi_conjunto.residents.routes import router as roles
from mi_conjunto.residents.routes_people import router as people


@pytest.mark.parametrize("router", [roles, people])
def test_routes_carry_the_community(router: APIRouter) -> None:
    paths = [route.path for route in router.routes if isinstance(route, APIRoute)]
    assert paths
    assert all(path.startswith("/communities/{community_id}/") for path in paths)
