"""(C) rule of gatehouse's temporary passes against PostgreSQL: two issues at once never pass the
unit's cap of active passes (the unit's lock is what holds it)."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.gatehouse.integration.support import build, short_codes

from mi_conjunto.gatehouse.adapters.postgres_repositories import (
    CommunityUnits,
    PostgresPassRepository,
)
from mi_conjunto.gatehouse.application.ports import TooManyActive
from mi_conjunto.gatehouse.application.temporary_passes import TemporaryPasses
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock, local_date


def test_two_issues_at_once_never_pass_the_units_pass_cap(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    building = build(session_factory, open_account, clock)
    community, unit = building.community, building.unit
    cap = 3
    competitors = 5
    start = Barrier(competitors)

    def issue(n: int) -> str:
        with session_factory() as session:
            set_community_context(session, community)
            use = TemporaryPasses(
                PostgresPassRepository(session),
                CommunityUnits(session),
                short_codes(session),
                clock,
            )
            start.wait()
            try:
                use.issue(community, unit, uuid4(), f"V{n}", local_date(clock.now()), None)
            except TooManyActive:
                session.rollback()
                return "rejected"
            session.commit()
            return "issued"

    with ThreadPoolExecutor(max_workers=competitors) as pool:
        outcomes = sorted(pool.map(issue, range(competitors)))

    assert outcomes == ["issued"] * cap + ["rejected"] * (competitors - cap)
    with session_factory() as session:
        set_community_context(session, community)
        stored = session.scalar(
            text("SELECT count(*) FROM gatehouse.temporary_pass WHERE status = 'active'")
        )
    assert stored == cap
