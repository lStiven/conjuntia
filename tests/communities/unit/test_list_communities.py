"""The ListCommunities use case, with a fake catalog."""

from datetime import UTC, datetime
from uuid import uuid4

from mi_conjunto.communities.application.list_communities import ListCommunities
from mi_conjunto.communities.domain.community import Community, CommunityId
from mi_conjunto.communities.domain.nit import Nit


class FakeCatalog:
    def __init__(self, communities: list[Community]) -> None:
        self.communities = communities

    def all(self) -> list[Community]:
        return self.communities


def community(name: str, nit: str) -> Community:
    return Community.register(
        id=CommunityId(uuid4()),
        name=name,
        nit=Nit.parse(nit),
        city="Bogotá",
        address="Calle 1",
        now=datetime(2026, 3, 1, 15, tzinfo=UTC),
    )


def test_returns_what_the_catalog_holds() -> None:
    held = [community("Alameda", "900123456-8"), community("Torres", "800197268-4")]
    assert ListCommunities(FakeCatalog(held))() == held


def test_an_empty_platform_has_no_communities() -> None:
    assert ListCommunities(FakeCatalog([]))() == []
