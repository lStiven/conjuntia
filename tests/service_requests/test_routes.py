"""Routes of service_requests live under a community: the current community arrives in the path."""

from mi_conjunto.service_requests.routes import router


def test_routes_carry_the_community() -> None:
    assert router.prefix.startswith("/communities/{community_id}/")
