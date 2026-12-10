"""(C) Convening twice at once with one Idempotency-Key: one assembly and one notice per owner.

PostgreSQL decides (unique `(community_id, idempotency_key)` and `ON CONFLICT DO NOTHING`):
the request whose insert writes the row queues the notice, the other answers with that row.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.residents.integration.support import ADMIN, member, new_community, new_unit, people

from mi_conjunto.assemblies.adapters.postgres_repositories import (
    CommunityRulesInForce,
    NotificationsNotices,
    PostgresAssemblyRepository,
)
from mi_conjunto.assemblies.application.convene import Assemblies
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock


def test_two_simultaneous_requests_with_one_key_create_one_assembly_and_one_notice(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community, "1")
    _, owner = member(session_factory, open_account, clock, community, "owner@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, unit, owner, ADMIN)
    competitors = 4
    start = Barrier(competitors)
    scheduled_at = clock.now() + timedelta(days=20)
    by = uuid4()

    def convene(n: int) -> tuple[str, bool]:
        with session_factory() as session:
            set_community_context(session, community)
            use = Assemblies(
                PostgresAssemblyRepository(session),
                CommunityRulesInForce(session),
                NotificationsNotices(session, clock),
                clock,
            )
            start.wait()  # every competitor reaches the insert at the same moment
            convened = use.convene(
                community,
                by,
                idempotency_key="the-one-key-001",
                title="Ordinaria",
                location=None,
                scheduled_at=scheduled_at,
            )
            session.commit()
            return str(convened.assembly.id), convened.created

    with ThreadPoolExecutor(max_workers=competitors) as pool:
        outcomes = list(pool.map(convene, range(competitors)))

    assert len({assembly_id for assembly_id, _ in outcomes}) == 1  # everyone got the same one
    assert sorted(created for _, created in outcomes) == [False] * (competitors - 1) + [True]
    with session_factory() as session:
        set_community_context(session, community)
        assert session.scalar(text("SELECT count(*) FROM assemblies.assembly")) == 1
        emails = session.scalar(
            text("SELECT count(*) FROM shared.job WHERE kind = 'notifications.send_email'")
        )
    assert emails == 1  # the owner got one notice, not one per request
