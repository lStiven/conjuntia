"""(C) Counting rules of a unit under simultaneous requests (residents `CLAUDE.md`, Tests (C)).

- A unit never ends up with 3 owners (H2).
- Two owners add the fifth household member at the same time: there are never 5 (H3).

Each scenario runs twice: through the use case, which locks the unit before counting, and
with the lock skipped, where the exclusion constraint alone must refuse the extra row.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier

import pytest
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.residents.adapters.postgres_repositories import PostgresRelationRepository
from mi_conjunto.residents.application.people import People
from mi_conjunto.residents.domain.person import Person
from mi_conjunto.residents.domain.relations import Relation, RelationKind, UnitFull
from mi_conjunto.shared.adapters.community_context import set_community_context

from .support import ADMIN, NOW, new_community, new_unit, people, register


class WithoutLock(PostgresRelationRepository):
    """A code path that forgot the lock. Every competitor waits after its read until all
    have read, so they all decide from the same stale state: only the constraint is left."""

    def __init__(self, session: Session, read: Barrier) -> None:
        super().__init__(session)
        self._read = read

    def lock_unit(self, community_id: CommunityId, unit_id: UnitId) -> bool:
        return True

    def not_ended(
        self, community_id: CommunityId, unit_id: UnitId, now: datetime
    ) -> list[Relation]:
        relations = super().not_ended(community_id, unit_id, now)
        self._read.wait()
        return relations


LOCKING = pytest.mark.parametrize("locked", [True, False], ids=["locked", "constraint only"])


def compete(
    session_factory: sessionmaker[Session],
    community_id: CommunityId,
    locked: bool,
    actions: list[Callable[[People], object]],
) -> list[str]:
    start, read = Barrier(len(actions)), Barrier(len(actions))

    def run(action: Callable[[People], object]) -> str:
        with session_factory() as session:  # own connection per competitor
            set_community_context(session, community_id)
            relations = None if locked else WithoutLock(session, read)
            use = people(session, relations=relations)
            start.wait()
            try:
                action(use)
            except UnitFull:  # the expected refusal, nothing else
                session.rollback()
                return "refused"
            session.commit()
            return "accepted"

    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        return sorted(pool.map(run, actions))


def stored(
    session_factory: sessionmaker[Session], community_id: CommunityId, unit: UnitId
) -> list[RelationKind]:
    with session_factory() as session:  # fresh session, as the application role
        set_community_context(session, community_id)
        relations = PostgresRelationRepository(session).not_ended(community_id, unit, NOW)
    return sorted(r.kind for r in relations)


@LOCKING
def test_a_unit_never_ends_up_with_3_owners(
    session_factory: sessionmaker[Session], locked: bool
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    candidates = [register(session_factory, community) for _ in range(3)]

    def owner(person: Person) -> Callable[[People], object]:
        return lambda use: use.register_owner(community, unit, person.id, ADMIN)

    outcomes = compete(session_factory, community, locked, [owner(p) for p in candidates])

    accepted = outcomes.count("accepted")
    if locked:  # one after the other: the first two fit
        assert outcomes == ["accepted", "accepted", "refused"]
    else:  # all read an empty unit and pick slot 1: the constraint lets one through
        assert outcomes == ["accepted", "refused", "refused"]
    assert stored(session_factory, community, unit) == [RelationKind.OWNER] * accepted


@LOCKING
def test_two_owners_adding_the_fifth_household_member_never_make_5(
    session_factory: sessionmaker[Session], locked: bool
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    first, second = register(session_factory, community), register(session_factory, community)
    members = [register(session_factory, community, minor=True) for _ in range(5)]
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session)
        use.register_owner(community, unit, first.id, ADMIN)
        use.register_owner(community, unit, second.id, ADMIN)
        for member, sponsor in zip(members[:3], (first, second, first), strict=True):
            use.register_household(community, unit, member.id, sponsor_id=sponsor.id, by=ADMIN)
    fourth, fifth = members[3:]

    def household(person: Person, sponsor: Person) -> Callable[[People], object]:
        return lambda use: use.register_household(
            community, unit, person.id, sponsor_id=sponsor.id, by=ADMIN
        )

    outcomes = compete(
        session_factory, community, locked, [household(fourth, first), household(fifth, second)]
    )

    assert outcomes == ["accepted", "refused"]
    kinds = stored(session_factory, community, unit)
    assert kinds.count(RelationKind.HOUSEHOLD) == 4
    assert kinds.count(RelationKind.OWNER) == 2
