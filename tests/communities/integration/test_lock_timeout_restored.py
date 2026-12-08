"""A repository lock waits at most its own `lock_timeout`, and gives the transaction back the one
it had: whatever the same transaction waits on afterwards (a unit row, another community's
work) is not cut short by a timeout meant for the first lock. Same rule as `residents` and
`account_status` (their tests are the model)."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_repository import PostgresCommunityRepository
from mi_conjunto.communities.adapters.postgres_rules_repository import PostgresRulesRepository
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.shared.adapters.community_context import set_community_context

from .test_unit_isolation import new_community

LOCK_TIMEOUT = text("SELECT current_setting('lock_timeout')")


def lock_community(session: Session, community_id: CommunityId) -> None:
    assert PostgresCommunityRepository(session, 200).lock(community_id)


def lock_rules(session: Session, community_id: CommunityId) -> None:
    set_community_context(session, community_id)
    PostgresRulesRepository(session, 200).lock(community_id)


@pytest.mark.parametrize("lock", [lock_community, lock_rules])
def test_the_lock_restores_the_transactions_own_lock_timeout(
    session_factory: sessionmaker[Session],
    lock: Callable[[Session, CommunityId], None],
) -> None:
    community_id = new_community(session_factory, "900123456-8")
    with session_factory.begin() as session:
        before = session.execute(LOCK_TIMEOUT).scalar_one()

        lock(session, community_id)

        assert session.execute(LOCK_TIMEOUT).scalar_one() == before
