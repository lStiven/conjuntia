"""The rules of a unit's relations (M8.1), decided by the domain without a database.

Registering, closing, the caps, not renewing and moving a lease through the API and
PostgreSQL are in tests/residents/integration; here the local-day edges, the slots shared
back to back and the rows no request can build.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.residents.domain.person import Document, DocumentType, Person, PersonId
from mi_conjunto.residents.domain.relations import (
    MAX_LEASE_AHEAD,
    MAX_LEASE_START_AHEAD,
    Relation,
    RelationConflict,
    RelationId,
    RelationKind,
    RelationNotFound,
    RelationRefused,
    UnitFull,
    UnitRelations,
    _most_at_once,
)
from mi_conjunto.shared.api import end_of_local_day, local_date, start_of_local_day

COMMUNITY = CommunityId(uuid4())
UNIT = UnitId(uuid4())
# 10:00 in Bogotá on 2 March 2026.
NOW = datetime(2026, 3, 2, 15, tzinfo=UTC)
TODAY = local_date(NOW)
OWNER, TENANT, HOUSEHOLD = RelationKind.OWNER, RelationKind.TENANT, RelationKind.HOUSEHOLD


def adult(name: str = "Ana Gómez") -> Person:
    return Person(
        id=PersonId(uuid4()),
        community_id=COMMUNITY,
        full_name=name,
        document=Document(DocumentType.CC, str(uuid4().int)[:10]),
        is_minor=False,
        invited_email="ana@example.com",
        created_at=NOW,
    )


def minor() -> Person:
    return Person(
        id=PersonId(uuid4()),
        community_id=COMMUNITY,
        full_name="Leo Gómez",
        document=None,
        is_minor=True,
        invited_email=None,
        created_at=NOW,
    )


def unit(relations: Iterable[Relation] = (), now: datetime = NOW) -> UnitRelations:
    return UnitRelations(COMMUNITY, UNIT, relations, now, uuid4)


def with_owner() -> tuple[UnitRelations, Person]:
    relations = unit()
    owner = adult("Olga Ruiz")
    relations.new_owner(owner)
    return relations, owner


def days(n: int) -> date:
    return TODAY + timedelta(days=n)


# Owners (rule 1).


def test_a_minor_is_never_owner_or_tenant() -> None:
    relations, owner = with_owner()
    with pytest.raises(RelationRefused, match="minor"):
        relations.new_owner(minor())
    with pytest.raises(RelationRefused, match="minor"):
        relations.new_tenant(minor(), owner.id, TODAY, days(30), max_tenants=2)


def test_a_person_of_another_community_is_not_found() -> None:
    stranger = Person(
        id=PersonId(uuid4()),
        community_id=CommunityId(uuid4()),
        full_name="Eva",
        document=Document(DocumentType.CC, "123456"),
        is_minor=False,
        invited_email="eva@example.com",
        created_at=NOW,
    )
    with pytest.raises(RelationNotFound):
        unit().new_owner(stranger)


# Tenants.


def test_only_an_owner_of_the_unit_registers_a_tenant() -> None:
    relations, _ = with_owner()
    with pytest.raises(RelationRefused, match="Only an owner"):
        relations.new_tenant(adult(), PersonId(uuid4()), TODAY, days(30), max_tenants=2)


def test_a_tenancy_starting_today_starts_now_and_ends_after_its_last_day() -> None:
    relations, owner = with_owner()
    tenancy = relations.new_tenant(adult(), owner.id, TODAY, days(30), max_tenants=2)
    assert tenancy.valid_from == NOW
    assert tenancy.valid_until == end_of_local_day(days(30))
    assert tenancy.sponsor_person_id is None


def test_a_future_tenancy_starts_at_the_local_midnight_of_its_day() -> None:
    relations, owner = with_owner()
    tenancy = relations.new_tenant(adult(), owner.id, days(10), days(40), max_tenants=2)
    assert tenancy.valid_from == start_of_local_day(days(10))
    assert not tenancy.active_at(NOW)


def test_the_start_is_today_up_to_90_days_ahead() -> None:
    relations, owner = with_owner()
    limit = MAX_LEASE_START_AHEAD.days
    relations.new_tenant(adult(), owner.id, days(limit), days(limit + 1), max_tenants=6)
    for start in (days(-1), days(limit + 1)):
        with pytest.raises(RelationRefused, match="starts today or within 90 days"):
            relations.new_tenant(adult(), owner.id, start, days(200), max_tenants=6)


def test_a_lease_end_has_a_ceiling_and_never_overflows() -> None:
    relations, owner = with_owner()
    limit = MAX_LEASE_AHEAD.days
    tenancy = relations.new_tenant(adult(), owner.id, TODAY, days(limit), max_tenants=6)
    for end in (days(limit + 1), date.max):
        with pytest.raises(RelationRefused, match="ends within 5 years"):
            relations.new_tenant(adult(), owner.id, TODAY, end, max_tenants=6)
        with pytest.raises(RelationRefused, match="ends within 5 years"):
            relations.change_lease_end(tenancy.id, end, by_owner=False, max_tenants=6)


def test_outgoing_and_incoming_tenants_share_a_slot_back_to_back() -> None:
    relations, owner = with_owner()
    outgoing = relations.new_tenant(adult(), owner.id, TODAY, days(30), max_tenants=1)
    relations.confirm_not_renewing(outgoing.id)
    incoming = relations.new_tenant(adult(), owner.id, days(31), days(400), max_tenants=1)
    assert outgoing.slot == incoming.slot == 1
    assert outgoing.valid_until == incoming.valid_from


def test_a_closed_tenancy_is_no_predecessor() -> None:
    relations, owner = with_owner()
    current = relations.new_tenant(adult(), owner.id, TODAY, days(30), max_tenants=1)
    relations.close(current.id)
    assert relations.new_tenant(adult(), owner.id, days(31), days(90), max_tenants=1).slot == 1


def test_a_future_tenant_may_become_owner_only_if_it_does_not_overlap() -> None:
    relations, owner = with_owner()
    future = adult()
    relations.new_tenant(future, owner.id, days(10), days(20), max_tenants=2)
    with pytest.raises(RelationConflict):
        relations.new_owner(future)  # owner from now on overlaps the future tenancy


# Household (rule 2).


def test_a_tenant_registers_at_most_the_community_rule() -> None:
    relations, owner = with_owner()
    tenant = adult()
    relations.new_tenant(tenant, owner.id, TODAY, days(30), max_tenants=2)
    relations.new_household(minor(), tenant.id, max_people_per_tenant=1)
    with pytest.raises(UnitFull, match="at most 1"):
        relations.new_household(minor(), tenant.id, max_people_per_tenant=1)
    # While the unit is leased the owner registers no household (approved 2026-12-07).
    with pytest.raises(RelationRefused, match="only the tenant"):
        relations.new_household(minor(), owner.id, max_people_per_tenant=1)


def test_a_tenant_is_never_also_household_of_the_unit() -> None:
    relations, owner = with_owner()
    tenant = adult()
    relations.new_tenant(tenant, owner.id, TODAY, days(30), max_tenants=2)
    with pytest.raises(RelationConflict):  # their own sponsored household member
        relations.new_household(tenant, tenant.id, max_people_per_tenant=4)
    other = adult()
    relations.new_tenant(other, owner.id, TODAY, days(30), max_tenants=2)
    with pytest.raises(RelationConflict):  # household of another tenant
        relations.new_household(other, tenant.id, max_people_per_tenant=4)


def test_the_sponsor_must_be_an_owner_or_tenant_of_this_unit() -> None:
    relations, _ = with_owner()
    with pytest.raises(RelationRefused, match="sponsor"):
        relations.new_household(minor(), PersonId(uuid4()), max_people_per_tenant=4)


# Lease end.


def test_the_new_end_must_be_after_today_after_the_start_and_different() -> None:
    relations, owner = with_owner()
    tenancy = relations.new_tenant(adult(), owner.id, days(10), days(30), max_tenants=2)
    with pytest.raises(RelationRefused, match="already ends"):
        relations.change_lease_end(tenancy.id, days(30), by_owner=False, max_tenants=2)
    with pytest.raises(RelationRefused, match="after today and after the start"):
        relations.change_lease_end(tenancy.id, days(5), by_owner=False, max_tenants=2)
    with pytest.raises(RelationRefused, match="after today and after the start"):
        relations.change_lease_end(tenancy.id, days(-1), by_owner=False, max_tenants=2)


def test_only_a_tenancy_has_a_lease_end() -> None:
    relations, owner = with_owner()
    ownership = relations.owner(owner.id)
    assert ownership is not None
    with pytest.raises(RelationRefused, match="Only a tenancy"):
        relations.change_lease_end(ownership.id, days(30), by_owner=False, max_tenants=2)


def _tenancy(start: date, end: date, **values: object) -> Relation:
    """A tenancy row as the repository would hand it over."""
    fields: dict[str, object] = {
        "id": RelationId(uuid4()),
        "community_id": COMMUNITY,
        "person_id": PersonId(uuid4()),
        "unit_id": UNIT,
        "kind": TENANT,
        "slot": 1,
        "sponsor_person_id": None,
        "valid_from": start_of_local_day(start),
        "valid_until": end_of_local_day(end),
    }
    return Relation(**{**fields, **values})  # type: ignore[arg-type]  # test data by name


def test_an_extension_never_overlaps_a_later_tenant() -> None:
    """Author, 2026-12-04: if the incoming tenant is late, their dates change instead. The
    use cases cannot reach it (a later tenant needs the earlier lease marked, and a marked
    lease is not extended), so it is checked on rows as the database could hold them."""
    relations, owner = with_owner()
    ownership = relations.owner(owner.id)
    assert ownership is not None
    first = _tenancy(TODAY, days(30))
    later = _tenancy(days(40), days(60), slot=2)
    current = unit([ownership, first, later])
    with pytest.raises(RelationConflict, match="change their dates first"):
        current.change_lease_end(first.id, days(45), by_owner=True, max_tenants=6)
    # Up to the day before the later tenant starts is still an extension.
    [change] = current.change_lease_end(first.id, days(39), by_owner=True, max_tenants=6)
    assert change.relation.valid_until == end_of_local_day(days(39))


def test_new_dates_never_overlap_a_later_tenant() -> None:
    relations, owner = with_owner()
    ownership = relations.owner(owner.id)
    assert ownership is not None
    incoming = _tenancy(days(31), days(90))
    after = _tenancy(days(91), days(200), slot=2)
    current = unit([ownership, incoming, after])
    with pytest.raises(RelationConflict, match="change their dates first"):
        current.change_dates(incoming.id, days(35), days(150), max_tenants=6)
    [change] = current.change_dates(incoming.id, days(35), days(90), max_tenants=6)
    assert change.relation.valid_from == start_of_local_day(days(35))


def test_an_extension_respects_a_lowered_tenant_cap() -> None:
    relations, owner = with_owner()
    first = relations.new_tenant(adult(), owner.id, TODAY, days(30), max_tenants=2)
    relations.new_tenant(adult(), owner.id, days(10), days(60), max_tenants=2)
    with pytest.raises(UnitFull, match="1 tenants"):
        relations.change_lease_end(first.id, days(45), by_owner=True, max_tenants=1)
    relations.change_lease_end(first.id, days(45), by_owner=True, max_tenants=2)


def test_a_marked_tenancy_moves_but_never_ends_later() -> None:
    relations, owner = with_owner()
    tenancy = relations.new_tenant(adult(), owner.id, days(10), days(40), max_tenants=2)
    relations.confirm_not_renewing(tenancy.id)
    with pytest.raises(RelationRefused, match="marked as not renewing"):
        relations.change_dates(tenancy.id, days(15), days(45), max_tenants=2)
    [change] = relations.change_dates(tenancy.id, days(15), None, max_tenants=2)
    assert change.relation.ending_confirmed_at == NOW  # still leaving, on the same day


def _tenancy_with_member() -> tuple[UnitRelations, Person, Relation, Relation, Person]:
    relations, owner = with_owner()
    tenant, member = adult(), adult("Mia Ruiz")
    tenancy = relations.new_tenant(tenant, owner.id, TODAY, days(30), max_tenants=2)
    household = relations.new_household(member, tenant.id, max_people_per_tenant=4)
    return relations, owner, tenancy, household, member


def _later_household(owner: Person, person_id: PersonId, slot: int) -> Relation:
    """A household row that starts after the lease ends. No use case writes one today (an
    owner's household starts when registered, and a later tenant blocks the extension
    first), but the extension still checks it under the lock rather than leave it to the
    database halfway through."""
    return Relation(
        id=RelationId(uuid4()),
        community_id=COMMUNITY,
        person_id=person_id,
        unit_id=UNIT,
        kind=HOUSEHOLD,
        slot=slot,
        sponsor_person_id=owner.id,
        valid_from=end_of_local_day(days(31)),
        valid_until=None,
    )


def test_an_extension_is_refused_when_a_following_member_is_household_again_later() -> None:
    relations, owner, tenancy, household, member = _tenancy_with_member()
    current = unit([*_current(relations), _later_household(owner, member.id, 2)])
    with pytest.raises(RelationConflict, match="already a household"):
        current.change_lease_end(tenancy.id, days(45), by_owner=True, max_tenants=2)
    assert household.slot == 1


def test_an_extension_is_refused_when_a_slot_is_taken_after_the_current_end() -> None:
    relations, owner, tenancy, household, _ = _tenancy_with_member()
    current = unit([*_current(relations), _later_household(owner, adult().id, household.slot)])
    with pytest.raises(UnitFull, match="holds that place"):
        current.change_lease_end(tenancy.id, days(45), by_owner=True, max_tenants=2)


def _current(relations: UnitRelations) -> list[Relation]:
    return list(relations._relations)  # the test rebuilds the same unit


# Changing the dates of a tenancy that has not started (approved 2026-12-04).


def test_new_dates_follow_the_limits_of_registering() -> None:
    relations, owner = with_owner()
    tenancy = relations.new_tenant(adult(), owner.id, days(10), days(40), max_tenants=2)
    with pytest.raises(RelationRefused, match="already has those dates"):
        relations.change_dates(tenancy.id, days(10), days(40), max_tenants=2)
    with pytest.raises(RelationRefused, match="within 90 days"):
        relations.change_dates(tenancy.id, days(91), days(120), max_tenants=2)
    with pytest.raises(RelationRefused, match="end before"):
        relations.change_dates(tenancy.id, days(50), None, max_tenants=2)


def test_new_dates_need_free_household_places() -> None:
    relations, owner = with_owner()
    for _ in range(3):  # registered before the lease
        relations.new_household(minor(), owner.id, max_people_per_tenant=4)
    tenant = adult()
    tenancy = relations.new_tenant(tenant, owner.id, days(10), days(20), max_tenants=2)
    member = relations.new_household(minor(), tenant.id, max_people_per_tenant=4)
    # The owner's members hold the other three places from now on, and the member's own
    # place is taken after day 31: at the new dates no household place is free.
    crowded = unit([*_current(relations), _later_household(owner, adult().id, member.slot)])
    with pytest.raises(UnitFull, match="no free household places"):
        crowded.change_dates(tenancy.id, days(30), days(60), max_tenants=2)


def test_moving_a_member_onto_their_own_later_household_is_refused() -> None:
    relations, owner, _, _, _ = _tenancy_with_member()
    tenant = adult()
    future = relations.new_tenant(tenant, owner.id, days(10), days(20), max_tenants=2)
    member = adult("Teo Ruiz")
    relations.new_household(member, tenant.id, max_people_per_tenant=4)
    crowded = unit([*_current(relations), _later_household(owner, member.id, 3)])
    with pytest.raises(RelationConflict, match="already a household"):
        crowded.change_dates(future.id, days(25), days(60), max_tenants=2)


# Invariants of a relation and helpers.


def test_a_relation_checks_its_own_shape() -> None:
    base = Relation(
        id=RelationId(uuid4()),
        community_id=COMMUNITY,
        person_id=PersonId(uuid4()),
        unit_id=UNIT,
        kind=OWNER,
        slot=1,
        sponsor_person_id=None,
        valid_from=NOW,
        valid_until=None,
    )
    for bad, message in (
        ({"slot": 3}, "slot"),
        ({"sponsor_person_id": PersonId(uuid4())}, "sponsor"),
        ({"kind": HOUSEHOLD}, "sponsor"),
        ({"kind": TENANT}, "end date"),
        ({"valid_until": NOW - timedelta(seconds=1)}, "end before"),
        ({"valid_from": NOW.replace(tzinfo=None)}, "UTC"),
    ):
        with pytest.raises(RelationRefused, match=message):
            Relation(**{**_fields(base), **bad})


def _fields(relation: Relation) -> dict[str, object]:
    return {name: getattr(relation, name) for name in Relation.__slots__}  # type: ignore[attr-defined]  # dataclass(slots=True)


def test_a_unit_refuses_relations_of_another_unit() -> None:
    stray = Relation(
        id=RelationId(uuid4()),
        community_id=COMMUNITY,
        person_id=PersonId(uuid4()),
        unit_id=UnitId(uuid4()),
        kind=OWNER,
        slot=1,
        sponsor_person_id=None,
        valid_from=NOW,
        valid_until=None,
    )
    with pytest.raises(ValueError, match="this unit"):
        unit([stray])


def test_most_at_once_counts_overlaps_and_treats_back_to_back_as_one() -> None:
    relations, owner = with_owner()
    a = relations.new_tenant(adult(), owner.id, TODAY, days(10), max_tenants=6)
    relations.confirm_not_renewing(a.id)
    b = relations.new_tenant(adult(), owner.id, days(11), days(20), max_tenants=6)
    c = relations.new_tenant(adult(), owner.id, days(5), days(15), max_tenants=6)
    start, until = NOW, end_of_local_day(days(30))
    assert _most_at_once([a, b], start, until) == 1
    assert _most_at_once([a, b, c], start, until) == 2
    assert _most_at_once([a, b, c], start, None) == 2
    assert _most_at_once([], start, until) == 0
