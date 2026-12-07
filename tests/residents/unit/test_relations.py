"""The rules of a unit's relations (M8.1), decided by the domain without a database."""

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


def test_two_owners_then_the_unit_is_full() -> None:
    relations = unit()
    first, second = relations.new_owner(adult()), relations.new_owner(adult())
    assert (first.slot, second.slot) == (1, 2)
    assert first.valid_from == NOW and first.valid_until is None
    with pytest.raises(UnitFull):
        relations.new_owner(adult())


def test_a_closed_owner_frees_the_place() -> None:
    relations = unit()
    first = relations.new_owner(adult())
    second = relations.new_owner(adult())
    [closed] = relations.close(first.id)
    later = unit([closed.relation, second], now=NOW + timedelta(hours=1))
    assert later.new_owner(adult()).slot == 1
    with pytest.raises(UnitFull):
        later.new_owner(adult())


def test_a_minor_is_never_owner_or_tenant() -> None:
    relations, owner = with_owner()
    with pytest.raises(RelationRefused, match="minor"):
        relations.new_owner(minor())
    with pytest.raises(RelationRefused, match="minor"):
        relations.new_tenant(minor(), owner.id, TODAY, days(30), max_tenants=2)


def test_the_same_person_is_not_owner_twice() -> None:
    relations = unit()
    person = adult()
    relations.new_owner(person)
    with pytest.raises(RelationConflict, match="already a owner"):
        relations.new_owner(person)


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


def test_a_unit_without_an_owner_takes_no_tenant_or_household() -> None:
    relations = unit()
    with pytest.raises(RelationRefused, match="Only an owner"):
        relations.new_tenant(adult(), PersonId(uuid4()), TODAY, days(30), max_tenants=2)
    with pytest.raises(RelationRefused, match="not an owner or a tenant"):
        relations.new_household(adult(), PersonId(uuid4()), max_people_per_tenant=4)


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


def test_a_tenancy_cannot_end_before_it_starts() -> None:
    relations, owner = with_owner()
    with pytest.raises(RelationRefused, match="end before"):
        relations.new_tenant(adult(), owner.id, days(5), days(4), max_tenants=2)
    one_day = relations.new_tenant(adult(), owner.id, days(5), days(5), max_tenants=2)
    assert one_day.valid_until - one_day.valid_from == timedelta(days=1)  # type: ignore[operator]  # a tenancy always ends


def test_a_lease_end_has_a_ceiling_and_never_overflows() -> None:
    relations, owner = with_owner()
    limit = MAX_LEASE_AHEAD.days
    tenancy = relations.new_tenant(adult(), owner.id, TODAY, days(limit), max_tenants=6)
    for end in (days(limit + 1), date.max):
        with pytest.raises(RelationRefused, match="ends within 5 years"):
            relations.new_tenant(adult(), owner.id, TODAY, end, max_tenants=6)
        with pytest.raises(RelationRefused, match="ends within 5 years"):
            relations.change_lease_end(tenancy.id, end, by_owner=False, max_tenants=6)


def test_the_tenant_cap_counts_tenants_at_the_same_time() -> None:
    relations, owner = with_owner()
    first = relations.new_tenant(adult(), owner.id, TODAY, days(30), max_tenants=2)
    relations.new_tenant(adult(), owner.id, TODAY, days(60), max_tenants=2)
    with pytest.raises(UnitFull, match="2 tenants"):
        relations.new_tenant(adult(), owner.id, days(10), days(20), max_tenants=2)
    # After the first lease ends (and its owner confirmed it ends) there is room again.
    relations.confirm_not_renewing(first.id)
    incoming = relations.new_tenant(adult(), owner.id, days(31), days(90), max_tenants=2)
    assert incoming.slot == 1


def test_outgoing_and_incoming_tenants_share_a_slot_back_to_back() -> None:
    relations, owner = with_owner()
    outgoing = relations.new_tenant(adult(), owner.id, TODAY, days(30), max_tenants=1)
    relations.confirm_not_renewing(outgoing.id)
    incoming = relations.new_tenant(adult(), owner.id, days(31), days(400), max_tenants=1)
    assert outgoing.slot == incoming.slot == 1
    assert outgoing.valid_until == incoming.valid_from


def test_a_successor_needs_the_current_tenant_to_be_leaving() -> None:
    """Approved 2026-12-04: nobody looks for a new tenant before the current one decided to
    leave. Tenants living there at the same time need no mark."""
    relations, owner = with_owner()
    current = relations.new_tenant(adult(), owner.id, TODAY, days(30), max_tenants=2)
    with pytest.raises(RelationConflict, match="has not confirmed leaving"):
        relations.new_tenant(adult(), owner.id, days(31), days(90), max_tenants=2)
    relations.new_tenant(adult(), owner.id, days(10), days(90), max_tenants=2)  # same time
    relations.confirm_not_renewing(current.id)
    relations.new_tenant(adult(), owner.id, days(31), days(90), max_tenants=2)


def test_a_closed_tenancy_is_no_predecessor() -> None:
    relations, owner = with_owner()
    current = relations.new_tenant(adult(), owner.id, TODAY, days(30), max_tenants=1)
    relations.close(current.id)
    assert relations.new_tenant(adult(), owner.id, days(31), days(90), max_tenants=1).slot == 1


def test_an_owner_cannot_be_tenant_of_their_unit_nor_the_reverse() -> None:
    relations, owner = with_owner()
    with pytest.raises(RelationConflict, match="owner of this unit cannot also be its tenant"):
        relations.new_tenant(owner, owner.id, TODAY, days(30), max_tenants=2)
    tenant = adult()
    relations.new_tenant(tenant, owner.id, TODAY, days(30), max_tenants=2)
    with pytest.raises(RelationConflict, match="tenant of this unit cannot also be its owner"):
        relations.new_owner(tenant)


def test_a_future_tenant_may_become_owner_only_if_it_does_not_overlap() -> None:
    relations, owner = with_owner()
    future = adult()
    relations.new_tenant(future, owner.id, days(10), days(20), max_tenants=2)
    with pytest.raises(RelationConflict):
        relations.new_owner(future)  # owner from now on overlaps the future tenancy


# Household (rule 2).


def test_four_household_members_then_the_unit_is_full_owners_not_counted() -> None:
    relations = unit()
    first, second = adult(), adult()
    relations.new_owner(first)
    relations.new_owner(second)
    for sponsor in (first, first, second, second):
        relations.new_household(minor(), sponsor.id, max_people_per_tenant=4)
    with pytest.raises(UnitFull, match="household places"):
        relations.new_household(minor(), first.id, max_people_per_tenant=4)


def test_a_household_member_has_a_sponsor_and_the_owners_range() -> None:
    relations, owner = with_owner()
    member = relations.new_household(minor(), owner.id, max_people_per_tenant=4)
    assert member.sponsor_person_id == owner.id
    assert (member.valid_from, member.valid_until) == (NOW, None)


def test_a_tenants_household_inherits_the_tenancy_even_a_future_one() -> None:
    relations, owner = with_owner()
    tenant = adult()
    tenancy = relations.new_tenant(tenant, owner.id, days(10), days(40), max_tenants=2)
    member = relations.new_household(minor(), tenant.id, max_people_per_tenant=4)
    assert (member.valid_from, member.valid_until) == (tenancy.valid_from, tenancy.valid_until)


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


def test_the_owners_household_registered_before_the_lease_stays_and_shares_the_four() -> None:
    relations, owner = with_owner()
    kept = [relations.new_household(minor(), owner.id, max_people_per_tenant=4) for _ in range(3)]
    tenant = adult()
    relations.new_tenant(tenant, owner.id, TODAY, days(30), max_tenants=2)
    assert all(m.valid_until is None for m in kept)
    relations.new_household(minor(), tenant.id, max_people_per_tenant=4)
    with pytest.raises(UnitFull):
        relations.new_household(minor(), tenant.id, max_people_per_tenant=4)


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


def test_a_tenants_household_counts_inside_the_same_four() -> None:
    relations, owner = with_owner()
    for _ in range(3):  # registered before the lease: they stay
        relations.new_household(minor(), owner.id, max_people_per_tenant=4)
    tenant = adult()
    relations.new_tenant(tenant, owner.id, TODAY, days(30), max_tenants=2)
    relations.new_household(minor(), tenant.id, max_people_per_tenant=4)
    with pytest.raises(UnitFull):
        relations.new_household(minor(), tenant.id, max_people_per_tenant=4)


def test_an_owner_is_not_household_of_their_own_unit() -> None:
    relations = unit()
    first, second = adult(), adult()
    relations.new_owner(first)
    relations.new_owner(second)
    with pytest.raises(RelationConflict):
        relations.new_household(first, second.id, max_people_per_tenant=4)


def test_the_sponsor_must_be_an_owner_or_tenant_of_this_unit() -> None:
    relations, _ = with_owner()
    with pytest.raises(RelationRefused, match="sponsor"):
        relations.new_household(minor(), PersonId(uuid4()), max_people_per_tenant=4)


def test_an_adult_household_member_cannot_be_added_twice() -> None:
    relations, owner = with_owner()
    member = adult()
    relations.new_household(member, owner.id, max_people_per_tenant=4)
    with pytest.raises(RelationConflict, match="already a household"):
        relations.new_household(member, owner.id, max_people_per_tenant=4)


# Closing.


def test_closing_an_owner_closes_only_the_household_they_sponsored() -> None:
    relations = unit()
    first, second = adult(), adult()
    owner_one = relations.new_owner(first)
    relations.new_owner(second)
    theirs = relations.new_household(minor(), first.id, max_people_per_tenant=4)
    others = relations.new_household(minor(), second.id, max_people_per_tenant=4)
    changes = relations.close(owner_one.id)
    closed = {c.relation.id: c for c in changes}
    assert set(closed) == {owner_one.id, theirs.id}
    assert others.id not in closed
    assert all(c.relation.valid_until == NOW and c.before.valid_until is None for c in changes)


def test_closing_a_tenant_closes_their_household_and_keeps_the_tenancy_history() -> None:
    relations, owner = with_owner()
    tenant = adult()
    tenancy = relations.new_tenant(tenant, owner.id, TODAY, days(30), max_tenants=2)
    member = relations.new_household(minor(), tenant.id, max_people_per_tenant=4)
    changes = relations.close(tenancy.id)
    assert [c.relation.id for c in changes] == [tenancy.id, member.id]
    assert changes[0].before == tenancy
    assert changes[0].relation.valid_until == NOW
    assert relations.get(tenancy.id).valid_until == NOW  # later decisions see it closed


def test_a_tenancy_that_has_not_started_is_cancelled_with_an_empty_range() -> None:
    relations, owner = with_owner()
    tenant = adult()
    tenancy = relations.new_tenant(tenant, owner.id, days(10), days(40), max_tenants=2)
    member = relations.new_household(minor(), tenant.id, max_people_per_tenant=4)
    changes = relations.close(tenancy.id)
    assert all(c.relation.cancelled for c in changes)
    assert changes[1].relation.id == member.id
    # A cancelled relation overlaps nothing and holds no slot.
    assert not changes[0].relation.overlaps(tenancy.valid_from, tenancy.valid_until)


def test_an_ended_relation_cannot_be_closed_again() -> None:
    """The repository hands over only relations that have not ended, so a closed one is no
    longer in the unit; and a household member closed earlier is skipped, not reopened."""
    relations, owner = with_owner()
    ownership = relations.owner(owner.id)
    assert ownership is not None
    [closing] = relations.close(ownership.id)
    later = unit([closing.relation], now=NOW + timedelta(seconds=1))
    with pytest.raises(RelationNotFound):
        later.close(ownership.id)


def test_closing_twice_in_the_same_decision_is_refused() -> None:
    relations, owner = with_owner()
    member = relations.new_household(minor(), owner.id, max_people_per_tenant=4)
    [closing] = relations.close(member.id)
    same_instant = unit([closing.relation], now=NOW)
    with pytest.raises(RelationNotFound):
        same_instant.close(member.id)


def test_closing_an_unknown_relation_is_not_found() -> None:
    with pytest.raises(RelationNotFound):
        unit().close(RelationId(uuid4()))


# Lease end.


def test_the_owner_extends_a_lease_and_the_household_follows() -> None:
    relations, owner = with_owner()
    tenant = adult()
    tenancy = relations.new_tenant(tenant, owner.id, TODAY, days(30), max_tenants=2)
    member = relations.new_household(minor(), tenant.id, max_people_per_tenant=4)
    changes = relations.change_lease_end(tenancy.id, days(90), by_owner=True, max_tenants=2)
    assert [c.relation.id for c in changes] == [tenancy.id, member.id]
    assert all(c.relation.valid_until == end_of_local_day(days(90)) for c in changes)
    assert all(c.before.valid_until == tenancy.valid_until for c in changes)


def test_an_owner_only_extends_the_administrator_may_shorten() -> None:
    relations, owner = with_owner()
    tenancy = relations.new_tenant(adult(), owner.id, TODAY, days(30), max_tenants=2)
    with pytest.raises(RelationRefused, match="only extend"):
        relations.change_lease_end(tenancy.id, days(10), by_owner=True, max_tenants=2)
    [change] = relations.change_lease_end(tenancy.id, days(10), by_owner=False, max_tenants=2)
    assert change.relation.valid_until == end_of_local_day(days(10))


def test_shortening_cancels_household_that_would_not_start() -> None:
    relations, owner = with_owner()
    tenant = adult()
    tenancy = relations.new_tenant(tenant, owner.id, days(10), days(60), max_tenants=2)
    member = relations.new_household(minor(), tenant.id, max_people_per_tenant=4)
    changes = relations.change_lease_end(tenancy.id, days(20), by_owner=False, max_tenants=2)
    assert {c.relation.id for c in changes} == {tenancy.id, member.id}
    assert all(not c.relation.cancelled for c in changes)
    assert changes[1].relation.valid_until == end_of_local_day(days(20))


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


def test_a_lease_marked_not_renewing_is_never_extended() -> None:
    """Author, 2026-12-04: once the owner decided not to renew, there is no extension; a
    late successor moves their own dates instead."""
    relations, owner = with_owner()
    tenancy = relations.new_tenant(adult(), owner.id, TODAY, days(30), max_tenants=2)
    relations.confirm_not_renewing(tenancy.id)
    with pytest.raises(RelationRefused, match="marked as not renewing"):
        relations.change_lease_end(tenancy.id, days(60), by_owner=True, max_tenants=2)
    with pytest.raises(RelationRefused, match="marked as not renewing"):
        relations.change_lease_end(tenancy.id, days(60), by_owner=False, max_tenants=2)


def test_a_marked_tenancy_moves_but_never_ends_later() -> None:
    relations, owner = with_owner()
    tenancy = relations.new_tenant(adult(), owner.id, days(10), days(40), max_tenants=2)
    relations.confirm_not_renewing(tenancy.id)
    with pytest.raises(RelationRefused, match="marked as not renewing"):
        relations.change_dates(tenancy.id, days(15), days(45), max_tenants=2)
    [change] = relations.change_dates(tenancy.id, days(15), None, max_tenants=2)
    assert change.relation.ending_confirmed_at == NOW  # still leaving, on the same day


def test_shortening_keeps_the_not_renewing_mark() -> None:
    relations, owner = with_owner()
    tenancy = relations.new_tenant(adult(), owner.id, TODAY, days(30), max_tenants=2)
    relations.confirm_not_renewing(tenancy.id)
    [change] = relations.change_lease_end(tenancy.id, days(20), by_owner=False, max_tenants=2)
    assert change.relation.ending_confirmed_at == NOW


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


# Not renewing (approved 2026-12-04).


def test_the_owner_marks_a_lease_as_not_renewing_once() -> None:
    relations, owner = with_owner()
    tenancy = relations.new_tenant(adult(), owner.id, TODAY, days(30), max_tenants=2)
    change = relations.confirm_not_renewing(tenancy.id)
    assert change.before.ending_confirmed_at is None
    assert change.relation.ending_confirmed_at == NOW
    assert change.relation.valid_until == tenancy.valid_until  # it still ends on its date
    with pytest.raises(RelationRefused, match="already marked"):
        relations.confirm_not_renewing(tenancy.id)


def test_only_a_tenancy_is_marked_as_not_renewing() -> None:
    relations, owner = with_owner()
    ownership = relations.owner(owner.id)
    assert ownership is not None
    with pytest.raises(RelationRefused, match="Only a tenancy"):
        relations.confirm_not_renewing(ownership.id)


# Changing the dates of a tenancy that has not started (approved 2026-12-04).


def test_a_late_tenant_moves_to_new_dates_and_the_household_follows() -> None:
    relations, owner = with_owner()
    tenant = adult()
    tenancy = relations.new_tenant(tenant, owner.id, days(10), days(40), max_tenants=2)
    member = relations.new_household(minor(), tenant.id, max_people_per_tenant=4)
    changes = relations.change_dates(tenancy.id, days(15), days(60), max_tenants=2)
    assert [c.relation.id for c in changes] == [tenancy.id, member.id]
    for change in changes:
        assert change.relation.valid_from == start_of_local_day(days(15))
        assert change.relation.valid_until == end_of_local_day(days(60))
        assert change.before.valid_from == start_of_local_day(days(10))


def test_without_a_new_end_the_last_day_stays() -> None:
    relations, owner = with_owner()
    tenancy = relations.new_tenant(adult(), owner.id, days(10), days(40), max_tenants=2)
    [change] = relations.change_dates(tenancy.id, days(12), None, max_tenants=2)
    assert change.relation.valid_until == tenancy.valid_until
    assert change.relation.valid_from == start_of_local_day(days(12))


def test_moving_to_today_starts_now() -> None:
    relations, owner = with_owner()
    tenancy = relations.new_tenant(adult(), owner.id, days(10), days(40), max_tenants=2)
    [change] = relations.change_dates(tenancy.id, TODAY, None, max_tenants=2)
    assert change.relation.valid_from == NOW


def test_only_a_tenancy_that_has_not_started_changes_its_dates() -> None:
    relations, owner = with_owner()
    started = relations.new_tenant(adult(), owner.id, TODAY, days(40), max_tenants=2)
    with pytest.raises(RelationRefused, match="has not started"):
        relations.change_dates(started.id, days(5), None, max_tenants=2)


def test_new_dates_follow_the_limits_of_registering() -> None:
    relations, owner = with_owner()
    tenancy = relations.new_tenant(adult(), owner.id, days(10), days(40), max_tenants=2)
    with pytest.raises(RelationRefused, match="already has those dates"):
        relations.change_dates(tenancy.id, days(10), days(40), max_tenants=2)
    with pytest.raises(RelationRefused, match="within 90 days"):
        relations.change_dates(tenancy.id, days(91), days(120), max_tenants=2)
    with pytest.raises(RelationRefused, match="end before"):
        relations.change_dates(tenancy.id, days(50), None, max_tenants=2)


def test_new_dates_respect_the_cap_and_the_predecessor() -> None:
    relations, owner = with_owner()
    current = relations.new_tenant(adult(), owner.id, TODAY, days(30), max_tenants=1)
    relations.confirm_not_renewing(current.id)
    incoming = relations.new_tenant(adult(), owner.id, days(31), days(90), max_tenants=1)
    with pytest.raises(UnitFull, match="1 tenants"):
        relations.change_dates(incoming.id, days(20), None, max_tenants=1)


def test_a_tenancy_moved_after_an_unmarked_one_needs_the_mark() -> None:
    relations, owner = with_owner()
    relations.new_tenant(adult(), owner.id, TODAY, days(30), max_tenants=2)
    alongside = relations.new_tenant(adult(), owner.id, days(10), days(40), max_tenants=2)
    with pytest.raises(RelationConflict, match="has not confirmed leaving"):
        relations.change_dates(alongside.id, days(35), days(60), max_tenants=2)


def test_moved_relations_take_free_slots_together() -> None:
    """The tenancy and its household are placed one after the other: two members of the
    moved tenancy never take the same slot."""
    relations, owner = with_owner()
    tenant = adult()
    tenancy = relations.new_tenant(tenant, owner.id, days(10), days(40), max_tenants=2)
    first = relations.new_household(minor(), tenant.id, max_people_per_tenant=4)
    second = relations.new_household(minor(), tenant.id, max_people_per_tenant=4)
    changes = relations.change_dates(tenancy.id, days(20), days(50), max_tenants=2)
    slots = {c.relation.id: c.relation.slot for c in changes}
    assert slots[first.id] != slots[second.id]
    assert relations.get(tenancy.id).valid_from == start_of_local_day(days(20))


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
