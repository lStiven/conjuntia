"""(C) rules of the short codes against PostgreSQL, with simultaneous sessions: wrong codes never
pass the limit of the unit nor of the staff account, and a code and a pass issued at once in a
unit never share their digits."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.gatehouse.integration.support import KEYS, build, short_codes
from tests.residents.integration.support import new_unit

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.adapters.postgres_repositories import (
    CommunityUnits,
    PostgresPassRepository,
    PostgresQrRepository,
    PostgresShortCodeFailures,
)
from mi_conjunto.gatehouse.application.ports import TooManyWrongCodes
from mi_conjunto.gatehouse.application.short_codes import TypedCodes, UnitShortCodes
from mi_conjunto.gatehouse.application.temporary_passes import TemporaryPasses
from mi_conjunto.gatehouse.application.visitor_qrs import VisitorQrs
from mi_conjunto.gatehouse.domain.short_code import ShortCodes
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock, local_date


@pytest.mark.parametrize(("shared", "limit"), [("unit", 5), ("account", 20)])
def test_wrong_codes_typed_at_once_never_pass_the_limit(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
    shared: str,
    limit: int,
) -> None:
    building = build(session_factory, open_account, clock)
    community = building.community
    already = limit - 2
    competitors = 5
    guard = uuid4()

    def attempt_at(n: int) -> tuple[UnitId, UUID]:
        """At one unit by different accounts, or by one account at different units."""
        return (building.unit, uuid4()) if shared == "unit" else (units[n], guard)

    units = [new_unit(session_factory, community, str(200 + n)) for n in range(competitors)]
    with session_factory.begin() as session:
        set_community_context(session, community)
        for n in range(already):
            unit, account = attempt_at(n % competitors)
            PostgresShortCodeFailures(session).record(community, unit, account, clock.now())
    start = Barrier(competitors)

    def guess(n: int) -> str:
        unit, account = attempt_at(n)
        with session_factory() as session:
            set_community_context(session, community)
            use = TypedCodes(
                short_codes(session),
                CommunityUnits(session),
                PostgresShortCodeFailures(session),
                clock,
            )
            start.wait()
            try:
                found = use.token(community, unit, account, "123456")
            except TooManyWrongCodes:
                session.rollback()
                return "waits"
            session.commit()
            return "missed" if found is None else "found"

    with ThreadPoolExecutor(max_workers=competitors) as pool:
        outcomes = sorted(pool.map(guess, range(competitors)))

    assert outcomes == ["missed"] * 2 + ["waits"] * 3
    with session_factory() as session:
        set_community_context(session, community)
        stored = session.scalar(text("SELECT count(*) FROM gatehouse.short_code_failure"))
    assert stored == limit


def colliding_pair(community: CommunityId) -> tuple[UUID, UUID]:
    codes = ShortCodes(KEYS)
    seen: dict[str, UUID] = {}
    while True:
        candidate = uuid4()
        twin = seen.setdefault(codes.of(community, candidate), candidate)
        if twin != candidate:
            return twin, candidate


def test_a_code_and_a_pass_issued_at_once_never_share_their_short_code(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    building = build(session_factory, open_account, clock)
    community, unit = building.community, building.unit
    twins = colliding_pair(community)
    today = local_date(clock.now())
    start = Barrier(2)

    def issue(n: int) -> UUID:
        draws = iter([twins[n], uuid4(), uuid4()])  # both would take the same six digits
        with session_factory() as session:
            set_community_context(session, community)
            units = CommunityUnits(session)
            qrs, passes = PostgresQrRepository(session), PostgresPassRepository(session)
            codes = UnitShortCodes(qrs, passes, KEYS, lambda: next(draws))
            start.wait()
            made: UUID
            if n == 0:
                made = (
                    VisitorQrs(qrs, units, codes, clock)
                    .issue(community, unit, uuid4(), "Ana", today, None)
                    .qr.id
                )
            else:
                made = (
                    TemporaryPasses(passes, units, codes, clock)
                    .issue(community, unit, uuid4(), "Luis", today, None)
                    .temporary_pass.id
                )
            session.commit()
            return made

    with ThreadPoolExecutor(max_workers=2) as pool:
        made = list(pool.map(issue, range(2)))

    assert len(set(made) & set(twins)) == 1  # one kept its draw, the other drew again
    with session_factory() as session:
        set_community_context(session, community)
        for issued in made:
            digits = ShortCodes(KEYS).of(community, issued)
            assert short_codes(session).token(community, unit, digits) is not None
