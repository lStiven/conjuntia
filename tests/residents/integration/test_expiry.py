"""The expiry job and the request-time questions of `residents.api` (M8.5), against PostgreSQL.

Enforcement is the query of the request, which refuses a relation the instant its `valid_until`
passes; the job only tells other modules afterwards, once.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.identity.api import AccountId
from mi_conjunto.residents.adapters.jobs import ANNOUNCE_EXPIRY, AnnounceExpiryHandler
from mi_conjunto.residents.adapters.postgres_repositories import (
    PostgresExpiry,
    PostgresRelationRepository,
)
from mi_conjunto.residents.api import (
    LeaseEnding,
    LeaseNotRenewing,
    Permission,
    TenancyEnded,
    has_permission,
    has_unit_access,
    is_owner,
)
from mi_conjunto.residents.application.expiry import NOTICE, AnnounceExpiry
from mi_conjunto.residents.application.ports import DueNotice, EndedRelation
from mi_conjunto.residents.domain.person import Person, PersonId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.adapters.events import EventBus
from mi_conjunto.shared.api import Job, ManualClock, local_date

from .support import (
    ADMIN,
    NOW,
    Published,
    make_administrator,
    member,
    new_community,
    new_unit,
    people,
    register,
)

TODAY = local_date(NOW)


class Lease:
    """One unit with an owner, a tenant and a household member under the tenant."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        days: int = 8,
        start: int = 0,
        nit: str = "900123456-8",
    ) -> None:
        self.factory = session_factory
        self.community = new_community(session_factory, nit)
        self.unit = new_unit(session_factory, self.community)
        self.owner = register(session_factory, self.community)
        self.tenant = register(session_factory, self.community)
        self.child = register(session_factory, self.community, minor=True)
        with session_factory.begin() as session:
            set_community_context(session, self.community)
            use = people(session)
            use.register_owner(self.community, self.unit, self.owner.id, ADMIN)
            self.tenancy = use.register_tenant(
                self.community,
                self.unit,
                self.tenant.id,
                owner_id=self.owner.id,
                start=TODAY + timedelta(days=start),
                end=TODAY + timedelta(days=days),
                by=ADMIN,
            )
            self.member = use.register_household(
                self.community, self.unit, self.child.id, sponsor_id=self.tenant.id, by=ADMIN
            )

    def announce(self, clock: ManualClock) -> list[object]:
        return announce(self.factory, self.community, clock)

    def access(self, person: Person, at: ManualClock) -> bool:
        with self.factory() as session:
            set_community_context(session, self.community)
            return has_unit_access(session, self.community, person.id, self.unit, at.now())


def announce(
    session_factory: sessionmaker[Session], community: CommunityId, clock: ManualClock
) -> list[object]:
    published = Published()
    with session_factory.begin() as session:
        set_community_context(session, community)
        AnnounceExpiry(PostgresExpiry(session), published, clock)(community)
    return published.events


def after(lease: Lease) -> ManualClock:
    """An instant just past the tenancy's end."""
    assert lease.tenancy.valid_until is not None
    return ManualClock(lease.tenancy.valid_until + timedelta(seconds=1))


def endings(events: list[object]) -> list[TenancyEnded]:
    return [event for event in events if isinstance(event, TenancyEnded)]


def test_an_ended_tenancy_and_its_household_are_announced_once(
    session_factory: sessionmaker[Session],
) -> None:
    lease = Lease(session_factory)
    assert endings(lease.announce(ManualClock(NOW))) == []

    clock = after(lease)
    first = endings(lease.announce(clock))

    assert {(e.person_id, e.unit_id) for e in first} == {
        (lease.tenant.id, lease.unit),
        (lease.child.id, lease.unit),
    }
    assert {e.at for e in first} == {lease.tenancy.valid_until}
    assert endings(lease.announce(clock)) == []  # each is announced once


def test_the_household_of_an_owner_is_not_a_tenancy_ending(
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)
    unit = new_unit(session_factory, community)
    owner, child = register(session_factory, community), register(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session)
        use.register_owner(community, unit, owner.id, ADMIN)
        member_ = use.register_household(community, unit, child.id, sponsor_id=owner.id, by=ADMIN)
        later = ManualClock(NOW + timedelta(hours=1))  # not an empty range: it really ended
        people(session, later).close(community, unit, member_.id, ADMIN)

    later = ManualClock(NOW + timedelta(days=1))
    assert endings(announce(session_factory, community, later)) == []
    assert announce(session_factory, community, later) == []  # and it is marked


def test_a_tenancy_cancelled_before_it_started_is_never_announced(
    session_factory: sessionmaker[Session],
) -> None:
    lease = Lease(session_factory, days=40, start=30)
    with session_factory.begin() as session:
        set_community_context(session, lease.community)
        people(session).close(lease.community, lease.unit, lease.tenancy.id, ADMIN)

    assert endings(lease.announce(ManualClock(NOW + timedelta(days=60)))) == []


def test_a_tenancy_closed_by_hand_is_announced_too(
    session_factory: sessionmaker[Session],
) -> None:
    lease = Lease(session_factory)
    with session_factory.begin() as session:
        set_community_context(session, lease.community)
        later = ManualClock(NOW + timedelta(hours=1))  # it started at NOW: closing then ends it
        people(session, later).close(lease.community, lease.unit, lease.tenancy.id, ADMIN)

    found = endings(lease.announce(ManualClock(NOW + timedelta(hours=2))))

    assert {e.person_id for e in found} == {lease.tenant.id, lease.child.id}


def test_a_lease_ending_inside_90_days_is_noticed_once_and_again_when_extended(
    session_factory: sessionmaker[Session],
) -> None:
    lease = Lease(session_factory, days=120)
    clock = ManualClock(NOW)
    assert lease.announce(clock) == []  # more than 90 days away

    clock.advance(timedelta(days=31))
    [notice] = lease.announce(clock)

    assert isinstance(notice, LeaseEnding)
    assert (notice.unit_id, notice.tenant_id) == (lease.unit, lease.tenant.id)
    assert notice.owner_ids == (lease.owner.id,)
    assert notice.ends_at == lease.tenancy.valid_until
    assert notice.not_renewing is False
    assert lease.announce(clock) == []  # once per end date

    with session_factory.begin() as session:  # extended: the new end gets its own notice
        set_community_context(session, lease.community)
        people(session, clock).change_lease_end(
            lease.community,
            lease.unit,
            lease.tenancy.id,
            end=TODAY + timedelta(days=140),
            owner_id=lease.owner.id,
            by=ADMIN,
        )
    assert lease.announce(clock) == []  # the new end is still more than 90 days away
    clock.advance(timedelta(days=20))
    [again] = lease.announce(clock)
    assert isinstance(again, LeaseEnding)
    assert again.ends_at > notice.ends_at


def test_a_lease_registered_with_less_than_90_days_left_is_noticed_at_once(
    session_factory: sessionmaker[Session],
) -> None:
    lease = Lease(session_factory, days=10)

    [notice] = lease.announce(ManualClock(NOW))

    assert isinstance(notice, LeaseEnding)
    assert NOTICE.days == 90


def test_a_lease_marked_not_renewing_tells_the_notice_so(
    session_factory: sessionmaker[Session],
) -> None:
    lease = Lease(session_factory, days=10)
    with session_factory.begin() as session:
        set_community_context(session, lease.community)
        people(session).confirm_not_renewing(
            lease.community, lease.unit, lease.tenancy.id, owner_id=lease.owner.id, by=ADMIN
        )

    [notice] = lease.announce(ManualClock(NOW))

    assert isinstance(notice, LeaseEnding)
    assert notice.not_renewing is True


def test_access_stops_the_instant_the_lease_ends_job_or_not(
    session_factory: sessionmaker[Session],
) -> None:
    lease = Lease(session_factory)
    assert lease.tenancy.valid_until is not None
    last = ManualClock(lease.tenancy.valid_until - timedelta(seconds=1))
    over = ManualClock(lease.tenancy.valid_until)

    for person in (lease.tenant, lease.child, lease.owner):
        assert lease.access(person, last) is True
    # The job has not run (nothing announced): the request-time check already refuses.
    assert lease.access(lease.tenant, over) is False
    assert lease.access(lease.child, over) is False
    assert lease.access(lease.owner, over) is True  # an owner has no end date


def test_is_owner_and_a_stranger(session_factory: sessionmaker[Session]) -> None:
    lease = Lease(session_factory)
    stranger = register(session_factory, lease.community)
    with session_factory() as session:
        set_community_context(session, lease.community)
        args = (lease.community, lease.owner.id, lease.unit, NOW)
        assert is_owner(session, *args) is True
        assert is_owner(session, lease.community, lease.tenant.id, lease.unit, NOW) is False
        assert has_unit_access(session, lease.community, stranger.id, lease.unit, NOW) is False
        # Another community's context never shows this one's relations.
        other = new_community(session_factory, nit="900123457-5")
        set_community_context(session, other)
        assert is_owner(session, lease.community, lease.owner.id, lease.unit, NOW) is False


def test_has_permission_follows_the_assignment_in_time(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
) -> None:
    clock = ManualClock(NOW)
    community = new_community(session_factory)
    _, person = member(session_factory, open_account, clock, community)
    make_administrator(session_factory, clock, community, person)
    with session_factory() as session:
        set_community_context(session, community)
        assert has_permission(session, community, person, Permission.UNITS_MANAGE, NOW) is True
        before = NOW - timedelta(days=1)
        assert has_permission(session, community, person, Permission.UNITS_MANAGE, before) is False
        assert (
            has_permission(session, community, PersonId(uuid4()), Permission.UNITS_MANAGE, NOW)
            is False
        )


def test_the_job_queues_its_successor_and_visits_every_community(
    session_factory: sessionmaker[Session],
) -> None:
    lease = Lease(session_factory)
    other = Lease(session_factory, nit="900123457-5")  # a second community
    seen: list[TenancyEnded] = []
    bus = EventBus()
    bus.subscribe(TenancyEnded, lambda _session, event: seen.append(event))
    clock = after(lease)
    handler = AnnounceExpiryHandler(bus.publisher, clock)
    job = Job(uuid4(), None, ANNOUNCE_EXPIRY, {}, 1)

    with session_factory.begin() as session:  # a global job: outside any community
        handler(session, job)

    assert {e.community_id for e in seen} == {lease.community, other.community}
    with session_factory() as session:
        queued = (
            session.execute(
                text(
                    "SELECT run_after - :now FROM shared.job WHERE kind = :k AND status = 'pending'"
                ),
                {"now": clock.now(), "k": ANNOUNCE_EXPIRY},
            )
            .scalars()
            .all()
        )
    assert queued == [timedelta(minutes=1)]


def test_two_runs_at_once_announce_each_ending_once(
    session_factory: sessionmaker[Session],
) -> None:
    """(C) Both runs claim, then hold their transaction open until both have claimed: without
    `SKIP LOCKED` the second would wait for the first's row locks and the barrier would break."""
    lease = Lease(session_factory)
    clock = after(lease)
    claimed = Barrier(2)

    def run(_: int) -> list[EndedRelation]:
        with session_factory() as session:
            set_community_context(session, lease.community)
            found = PostgresExpiry(session).claim_ended(lease.community, clock.now(), 100)
            claimed.wait(timeout=10)
            session.commit()
        return list(found)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, range(2)))

    # Each row went to one run only (they may split them): the tenant and the household, once.
    assert sorted(e.person_id for run_ in results for e in run_) == sorted(
        [lease.tenant.id, lease.child.id]
    )


def test_a_notice_of_another_community_is_never_claimed(
    session_factory: sessionmaker[Session],
) -> None:
    lease = Lease(session_factory, days=10)
    other = new_community(session_factory, nit="900123457-5")
    with session_factory.begin() as session:
        set_community_context(session, other)
        assert PostgresExpiry(session).claim_due_notices(other, NOW, NOTICE, 100) == []
    with session_factory.begin() as session:
        set_community_context(session, lease.community)
        assert (
            len(PostgresExpiry(session).claim_due_notices(lease.community, NOW, NOTICE, 100)) == 1
        )


def test_a_tenant_who_later_became_owner_has_no_tenancy_ending_for_their_household(
    session_factory: sessionmaker[Session],
) -> None:
    """The sponsor was a tenant of the unit once; the household member is the owner's."""
    lease = Lease(session_factory)
    clock = after(lease)
    with session_factory.begin() as session:
        set_community_context(session, lease.community)
        use = people(session, clock)
        use.register_owner(lease.community, lease.unit, lease.tenant.id, ADMIN)  # bought it
        guest = register(session_factory, lease.community)
        member_ = use.register_household(
            lease.community, lease.unit, guest.id, sponsor_id=lease.tenant.id, by=ADMIN
        )
    lease.announce(clock)  # the tenancy and its own household are announced and marked
    later = ManualClock(clock.now() + timedelta(hours=1))
    with session_factory.begin() as session:
        set_community_context(session, lease.community)
        people(session, later).close(lease.community, lease.unit, member_.id, ADMIN)

    assert endings(lease.announce(ManualClock(later.now() + timedelta(hours=1)))) == []


def test_an_extension_that_raced_the_claim_is_announced_at_its_new_end(
    session_factory: sessionmaker[Session],
) -> None:
    lease = Lease(session_factory)
    over = after(lease)
    lease.announce(over)  # the job claimed the row an instant before the extension landed
    with session_factory.begin() as session:  # the extension's own update, as `save` writes it
        set_community_context(session, lease.community)
        repository = PostgresRelationRepository(session)
        [tenancy] = [
            r
            for r in repository.not_ended(lease.community, lease.unit, NOW)
            if r.id == lease.tenancy.id
        ]
        repository.save([replace(tenancy, valid_until=over.now() + timedelta(days=5))])

    again = ManualClock(over.now() + timedelta(days=6))

    assert {e.person_id for e in endings(lease.announce(again))} == {lease.tenant.id}


def test_a_failing_reaction_rolls_back_the_claims_and_the_successor(
    session_factory: sessionmaker[Session],
) -> None:
    lease = Lease(session_factory)
    clock = after(lease)
    bus = EventBus()

    def broken(_session: Session, _event: TenancyEnded) -> None:
        raise RuntimeError("a reaction failed")

    bus.subscribe(TenancyEnded, broken)
    handler = AnnounceExpiryHandler(bus.publisher, clock)

    with pytest.raises(RuntimeError), session_factory.begin() as session:
        handler(session, Job(uuid4(), None, ANNOUNCE_EXPIRY, {}, 1))

    assert len(endings(lease.announce(clock))) == 2  # nothing stayed marked
    with session_factory() as session:
        pending = session.execute(
            text("SELECT count(*) FROM shared.job WHERE kind = :k"), {"k": ANNOUNCE_EXPIRY}
        ).scalar_one()
    assert pending == 0  # the successor rolled back too


def test_a_cancelled_future_tenancy_is_never_noticed(
    session_factory: sessionmaker[Session],
) -> None:
    lease = Lease(session_factory, days=40, start=30)  # starts inside the 90-day window
    with session_factory.begin() as session:
        set_community_context(session, lease.community)
        people(session).close(lease.community, lease.unit, lease.tenancy.id, ADMIN)

    assert lease.announce(ManualClock(NOW)) == []


def test_two_runs_at_once_notice_each_lease_once(
    session_factory: sessionmaker[Session],
) -> None:
    """(C) Same shape as the endings test, for the 90-day notices: without `FOR UPDATE ...
    SKIP LOCKED` the second run would wait for the first's locks and the barrier would break,
    or both would send the notice."""
    lease = Lease(session_factory, days=10)
    claimed = Barrier(2)

    def run(community: CommunityId) -> list[DueNotice]:
        with session_factory() as session:
            set_community_context(session, community)
            found = PostgresExpiry(session).claim_due_notices(community, NOW, NOTICE, 100)
            claimed.wait(timeout=10)
            session.commit()
        return found

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, [lease.community, lease.community]))

    assert sum(len(r) for r in results) == 1


def test_marking_not_renewing_publishes_it_for_the_tenant(
    session_factory: sessionmaker[Session],
) -> None:
    lease = Lease(session_factory)
    assert lease.tenancy.valid_until is not None
    published = Published()
    with session_factory.begin() as session:
        set_community_context(session, lease.community)
        people(session, events=published).confirm_not_renewing(
            lease.community, lease.unit, lease.tenancy.id, owner_id=lease.owner.id, by=ADMIN
        )

    assert published.events == [
        LeaseNotRenewing(lease.community, lease.unit, lease.tenant.id, lease.tenancy.valid_until)
    ]
