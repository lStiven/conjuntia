"""Unit repository additions and the public coefficients function, as the application role."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_unit_repository import PostgresUnitRepository
from mi_conjunto.communities.api import unit_coefficients
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.unit import UnitId
from mi_conjunto.shared.adapters.community_context import set_community_context

from .test_unit_isolation import insert_as, new_community, unit


def test_coefficients_are_scoped_to_the_community(session_factory: sessionmaker[Session]) -> None:
    a = new_community(session_factory, "900123456-8")
    b = new_community(session_factory, "800197268-4")
    mine, foreign = unit(a, number="1"), unit(b, number="1")
    assert insert_as(session_factory, a, mine)
    assert insert_as(session_factory, b, foreign)

    with session_factory() as session:
        set_community_context(session, a)
        repo = PostgresUnitRepository(session)
        assert repo.coefficients_by_key(a) == {(mine.tower, "1"): Decimal("1.500000")}
        assert repo.coefficients_by_key(b) == {}
        wanted = [mine.id, foreign.id, UnitId(uuid4())]
        assert unit_coefficients(session, a, wanted) == {mine.id: Decimal("1.500000")}
        assert unit_coefficients(session, a, []) == {}
        assert unit_coefficients(session, CommunityId(uuid4()), wanted) == {}
