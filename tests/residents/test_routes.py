"""Routes of residents live under a community: the current community arrives in the path."""

from mi_conjunto.residents.routes import router


def test_routes_carry_the_community() -> None:
    paths = [route.path for route in router.routes if hasattr(route, "path")]
    assert paths
    assert all(path.startswith("/communities/{community_id}/") for path in paths)
