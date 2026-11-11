"""Identity routes do not depend on a community: login happens before choosing one."""

from mi_conjunto.identity.routes import router


def test_routes_do_not_carry_a_community() -> None:
    assert router.prefix == "/identity"
