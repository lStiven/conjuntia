"""Community routes are the root of everything that hangs from a community."""

from mi_conjunto.communities.routes import router


def test_routes_start_at_communities() -> None:
    assert router.prefix == "/communities"
