"""PostgresCommunityRepository against a real database."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_repository import PostgresCommunityRepository
from mi_conjunto.communities.adapters.tables import CommunityRow
from mi_conjunto.communities.api import community_ids
from mi_conjunto.communities.application.register_community import (
    NitAlreadyRegistered,
    RegisterCommunity,
    RegisterCommunityCommand,
)
from mi_conjunto.communities.domain.community import Community, CommunityId
from mi_conjunto.communities.domain.nit import Nit
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2026, 3, 1, 15, 30, tzinfo=UTC)
NIT = "900123456-8"


def community(nit: str = NIT) -> Community:
    return Community.register(
        id=CommunityId(uuid4()),
        name="Torres del Parque",
        nit=Nit.parse(nit),
        city="Bogotá",
        address="Calle 26 # 5-60",
        now=NOW,
    )


def count(session_factory: sessionmaker[Session]) -> int:
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(CommunityRow)) or 0


def test_a_saved_community_comes_back_equal(session_factory: sessionmaker[Session]) -> None:
    original = community()
    with session_factory.begin() as session:
        assert PostgresCommunityRepository(session).add(original)

    with session_factory() as session:
        assert PostgresCommunityRepository(session).get(original.id) == original


def test_an_unknown_id_is_none(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as session:
        assert PostgresCommunityRepository(session).get(CommunityId(uuid4())) is None


def test_a_repeated_nit_is_not_saved(session_factory: sessionmaker[Session]) -> None:
    with session_factory.begin() as session:
        repository = PostgresCommunityRepository(session)
        assert repository.add(community())
        assert not repository.add(community())
    assert count(session_factory) == 1


def test_the_database_rejects_blank_text_on_its_own(
    session_factory: sessionmaker[Session],
) -> None:
    with (
        pytest.raises(IntegrityError, match="ck_community_name_not_blank"),
        session_factory.begin() as session,
    ):
        session.execute(
            text(
                "INSERT INTO communities.community (id, name, nit, city, address, created_at) "
                "VALUES (:id, ' ', :nit, 'Bogotá', 'Calle 1', now())"
            ),
            {"id": uuid4(), "nit": NIT},
        )


def test_same_nit_registered_at_once_by_two_instances(
    session_factory: sessionmaker[Session],
) -> None:
    competitors = 2
    start = Barrier(competitors)

    def register(_: int) -> str:
        with session_factory.begin() as session:  # own connection per competitor
            use_case = RegisterCommunity(PostgresCommunityRepository(session), ManualClock(NOW))
            start.wait()
            try:
                use_case(
                    RegisterCommunityCommand(
                        name="Torres del Parque", nit=NIT, city="Bogotá", address="Calle 1"
                    )
                )
            except NitAlreadyRegistered:
                return "rejected"
            return "created"

    with ThreadPoolExecutor(max_workers=competitors) as pool:
        outcomes = sorted(pool.map(register, range(competitors)))

    assert outcomes == ["created", "rejected"]
    assert count(session_factory) == 1


def test_community_ids_lists_every_community(session_factory: sessionmaker[Session]) -> None:
    first, second = community("900123456-8"), community("800197268-4")
    with session_factory.begin() as session:
        repository = PostgresCommunityRepository(session)
        assert repository.add(first)
        assert repository.add(second)

    with session_factory() as session:
        assert sorted(community_ids(session)) == sorted([first.id, second.id])
