"""A person's relation with a unit, and the rules for starting, closing and changing them.

Every relation is the half-open range `[valid_from, valid_until)` in UTC (`None`: open). A
relation is closed by setting `valid_until`, never deleted; one that had not started yet is
cancelled with `valid_until = valid_from`, an empty range that overlaps nothing.

`UnitRelations` decides against the relations of one unit that have not ended, read under
the unit's lock, so two requests on the same unit decide one after the other. The database
repeats the caps with exclusion constraints on `(unit, kind, slot)` and `(unit, person,
kind)`, so a path that forgot the lock still cannot break them.

Slots: each relation of a capped kind holds a numbered slot over its range (owners 1..2,
household 1..4, tenants 1..6). A new relation takes the lowest slot free over its whole
range, so an outgoing and an incoming tenant can share a slot. When every slot is used at
some point of the range the request is refused even if fewer are used at once; that needs
future ranges and slots freed and taken again around them.

Leases (approved 2026-12-04): a lease is never renewed by itself. The owner extends it, or
marks it "not renewing"; only then may a successor be registered after it. An extension
never overlaps a later tenant: the later tenant's dates are changed instead.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Final, NewType
from uuid import UUID

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.residents.domain.person import Person, PersonId
from mi_conjunto.shared.api import DomainError, end_of_local_day, local_date, start_of_local_day

RelationId = NewType("RelationId", UUID)


class RelationKind(StrEnum):
    OWNER = "owner"
    TENANT = "tenant"
    HOUSEHOLD = "household"


MAX_OWNERS: Final = 2  # rule 1
MAX_HOUSEHOLD: Final = 4  # rule 2, owners not counted
MAX_TENANT_SLOTS: Final = 6  # the top of the `max_tenants_per_unit` range
SLOTS: Final = {
    RelationKind.OWNER: MAX_OWNERS,
    RelationKind.HOUSEHOLD: MAX_HOUSEHOLD,
    RelationKind.TENANT: MAX_TENANT_SLOTS,
}
# How far ahead a tenancy may start (approved 2026-12-04; a per-community rule if needed).
MAX_LEASE_START_AHEAD: Final = timedelta(days=90)
# A technical ceiling, not a legal figure (2026-12-07): no lease ends further than this from
# now, so a typo cannot reach a date `end_of_local_day` cannot represent.
MAX_LEASE_AHEAD: Final = timedelta(days=5 * 366)
# Kinds one person may not hold in the same unit at overlapping times (approved 2026-12-04;
# tenant and household added 2026-12-07: a tenant is the holder, never also a member).
_EXCLUSIVE: Final = {
    RelationKind.OWNER: frozenset({RelationKind.TENANT, RelationKind.HOUSEHOLD}),
    RelationKind.TENANT: frozenset({RelationKind.OWNER, RelationKind.HOUSEHOLD}),
    RelationKind.HOUSEHOLD: frozenset({RelationKind.OWNER, RelationKind.TENANT}),
}
_NONE: Final[frozenset[RelationId]] = frozenset()


class RelationRefused(DomainError):
    """A rule refuses the change (bad dates, wrong person, nothing to change): 422."""


class UnitFull(DomainError):
    """A cap of the unit would be passed (owners, household, tenants): 409."""


class RelationConflict(DomainError):
    """The person already holds a relation that excludes this one, or a later tenant is in
    the way: 409."""


class RelationNotFound(DomainError):
    """No such relation (or person) in this unit: 404."""


@dataclass(frozen=True, slots=True)
class Relation:
    id: RelationId
    community_id: CommunityId
    person_id: PersonId
    unit_id: UnitId
    kind: RelationKind
    slot: int
    sponsor_person_id: PersonId | None
    valid_from: datetime
    valid_until: datetime | None
    # When the owner marked the tenancy "not renewing" (approved 2026-12-04).
    ending_confirmed_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.ending_confirmed_at is not None and self.kind is not RelationKind.TENANT:
            raise RelationRefused("Only a tenancy is marked as not renewing")
        if not 1 <= self.slot <= SLOTS[self.kind]:
            raise RelationRefused(f"A {self.kind} slot is between 1 and {SLOTS[self.kind]}")
        if (self.kind is RelationKind.HOUSEHOLD) != (self.sponsor_person_id is not None):
            raise RelationRefused("Only a household member has a sponsor, and always has one")
        if self.kind is RelationKind.TENANT and self.valid_until is None:
            raise RelationRefused("A tenancy has an end date")
        if self.valid_until is not None and self.valid_until < self.valid_from:
            raise RelationRefused("A relation cannot end before it starts")
        for instant in (self.valid_from, self.valid_until, self.ending_confirmed_at):
            if instant is not None and instant.utcoffset() != timedelta(0):
                raise RelationRefused("Validity instants are in UTC")

    @property
    def cancelled(self) -> bool:
        return self.valid_until == self.valid_from

    def overlaps(self, start: datetime, until: datetime | None) -> bool:
        if self.cancelled or (until is not None and until <= start):
            return False
        return (until is None or self.valid_from < until) and (
            self.valid_until is None or start < self.valid_until
        )

    def active_at(self, instant: datetime) -> bool:
        return self.overlaps(instant, instant + timedelta(microseconds=1))

    def ended(self, now: datetime) -> bool:
        return self.cancelled or (self.valid_until is not None and self.valid_until <= now)

    def closing_at(self, now: datetime) -> datetime:
        """The `valid_until` that ends it now: now, or its own start if it has not begun."""
        return max(now, self.valid_from)


@dataclass(frozen=True, slots=True)
class Change:
    """A relation as it was (`before`) and as it is now (`relation`), same id."""

    relation: Relation
    before: Relation


class UnitRelations:
    """The relations of one unit that had not ended at `now`, read under the unit's lock."""

    def __init__(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        relations: Iterable[Relation],
        now: datetime,
        new_id: Callable[[], UUID],
    ) -> None:
        self._community_id = community_id
        self._unit_id = unit_id
        self._relations = [r for r in relations if not r.ended(now)]
        self._now = now
        self._new_id = new_id
        for relation in self._relations:
            if relation.community_id != community_id or relation.unit_id != unit_id:
                raise ValueError("Every relation must belong to this unit")

    @property
    def now(self) -> datetime:
        """The instant every decision on this object is taken at."""
        return self._now

    def owner(self, person_id: PersonId) -> Relation | None:
        return next(
            (
                r
                for r in self._of(RelationKind.OWNER)
                if r.person_id == person_id and r.active_at(self._now)
            ),
            None,
        )

    def has_owner(self) -> bool:
        return any(r.active_at(self._now) for r in self._of(RelationKind.OWNER))

    def get(self, relation_id: RelationId) -> Relation:
        for relation in self._relations:
            if relation.id == relation_id:
                return relation
        raise RelationNotFound("No such relation in this unit")

    # Starting a relation.

    def new_owner(self, person: Person) -> Relation:
        """Rule 1: only the administrator registers owners (the caller's permission, M8.2)."""
        self._adult(person)
        return self._start(person, RelationKind.OWNER, self._now, None, None)

    def new_tenant(
        self,
        person: Person,
        owner_id: PersonId,
        start: date,
        end: date,
        max_tenants: int,
    ) -> Relation:
        """Only an active owner of the unit registers a tenant (approved 2026-12-04). `start`
        is today or up to `MAX_LEASE_START_AHEAD` later; `end` is the last day included."""
        self._adult(person)
        if self.owner(owner_id) is None:
            raise RelationRefused("Only an owner of this unit registers its tenants")
        valid_from, until = self._lease_range(start, end)
        self._check_tenancy(valid_from, until, max_tenants, _NONE)
        return self._start(person, RelationKind.TENANT, valid_from, until, None)

    def new_household(
        self, person: Person, sponsor_id: PersonId, max_people_per_tenant: int
    ) -> Relation:
        """Rule 2. The sponsor is an owner of the unit now, or one of its tenants whose
        tenancy has not ended (a future one included); the member inherits that tenancy."""
        sponsor = self.owner(sponsor_id) or self._tenancy_of(sponsor_id)
        if sponsor is None:
            raise RelationRefused("The sponsor is not an owner or a tenant of this unit")
        if sponsor.kind is RelationKind.OWNER:
            if self._of(RelationKind.TENANT):  # current or future: the tenant manages the home
                raise RelationRefused(
                    "While the unit is leased, only the tenant registers household"
                )
            valid_from, until = self._now, None
        else:
            valid_from, until = max(self._now, sponsor.valid_from), sponsor.valid_until
            sponsored = [
                r for r in self._of(RelationKind.HOUSEHOLD) if r.sponsor_person_id == sponsor_id
            ]
            if _most_at_once(sponsored, valid_from, until) >= max_people_per_tenant:
                raise UnitFull(
                    f"A tenant registers at most {max_people_per_tenant} people in this community"
                )
        return self._start(person, RelationKind.HOUSEHOLD, valid_from, until, sponsor_id)

    # Closing and changing.

    def close(self, relation_id: RelationId) -> list[Change]:
        """Ends it now, or cancels it if it has not started. Closing an owner or a tenant also
        closes the household members they sponsored over that relation."""
        relation = self.get(relation_id)
        changes = [self._closed(relation)]
        if relation.kind is not RelationKind.HOUSEHOLD:
            changes += [self._closed(member) for member in self._members(relation)]
        return self._applied(changes)

    def confirm_not_renewing(self, relation_id: RelationId) -> Change:
        """The owner confirms the tenancy ends on its date: a successor may follow it."""
        tenancy = self._tenancy(relation_id)
        if tenancy.ending_confirmed_at is not None:
            raise RelationRefused("The lease is already marked as not renewing")
        [change] = self._applied([Change(replace(tenancy, ending_confirmed_at=self._now), tenancy)])
        return change

    def change_lease_end(  # noqa: C901 - debt from before C90 (2026-12-15)
        self, relation_id: RelationId, end: date, by_owner: bool, max_tenants: int
    ) -> list[Change]:
        """Before it expires, the owner extends a tenancy (renewing it); the administrator may
        also shorten it. Its household follows it. A tenancy marked "not renewing" is never
        extended, and an extension never overlaps a later tenant (author, 2026-12-04)."""
        tenancy = self._tenancy(relation_id)
        assert tenancy.valid_until is not None  # a tenancy always ends
        until = self._lease_end(end)
        if until == tenancy.valid_until:
            raise RelationRefused("The lease already ends that day")
        if until <= max(self._now, tenancy.valid_from):
            raise RelationRefused("The new end must be after today and after the start")
        if by_owner and until < tenancy.valid_until:
            raise RelationRefused("An owner may only extend a lease")
        members = self._members(tenancy)
        # A member that ends earlier does not follow the lease.
        following = [m for m in members if m.valid_until == tenancy.valid_until]
        renewed = replace(tenancy, valid_until=until)
        if until > tenancy.valid_until:
            extension = (tenancy.valid_until, until)
            self._check_extensible(tenancy, *extension)
            if _most_at_once(self._others(RelationKind.TENANT, {tenancy.id}), *extension) >= (
                max_tenants
            ):
                raise UnitFull(f"This unit already has {max_tenants} tenants at that time")
            moving = {tenancy.id, *(m.id for m in following)}
            self._check_exclusive(tenancy.person_id, RelationKind.TENANT, *extension, moving)
            for member in following:
                self._check_exclusive(member.person_id, RelationKind.HOUSEHOLD, *extension, moving)
            for relation in (tenancy, *following):
                if not self._slot_free(relation.kind, relation.slot, *extension, moving):
                    raise UnitFull("Another relation holds that place after the current end")
        changes = [Change(renewed, tenancy)]
        for member in members:
            if member.valid_until == tenancy.valid_until or (
                member.valid_until is not None and member.valid_until > until
            ):
                new_until = max(until, member.valid_from)  # cancelled if it would not start
                changes.append(Change(replace(member, valid_until=new_until), member))
        return self._applied(changes)

    def change_dates(
        self, relation_id: RelationId, start: date, end: date | None, max_tenants: int
    ) -> list[Change]:
        """A tenancy that has not started moves to new dates (the end stays when not given),
        with the limits of registering it; its household follows. A later end is held to the
        rules of an extension (author, 2026-12-04)."""
        tenancy = self._tenancy(relation_id)
        if tenancy.valid_from <= self._now:
            raise RelationRefused("Only a tenancy that has not started changes its start")
        assert tenancy.valid_until is not None  # a tenancy always ends
        last_day = local_date(tenancy.valid_until - timedelta(microseconds=1))
        valid_from, until = self._lease_range(start, last_day if end is None else end)
        if (valid_from, until) == (tenancy.valid_from, tenancy.valid_until):
            raise RelationRefused("The lease already has those dates")
        if until > tenancy.valid_until:
            self._check_extensible(tenancy, max(valid_from, tenancy.valid_until), until)
        members = self._members(tenancy)
        moving = frozenset({tenancy.id, *(m.id for m in members)})
        self._check_tenancy(valid_from, until, max_tenants, moving)
        changes: list[Change] = []
        taken: list[Relation] = []  # moved relations already placed, for the next slots
        for relation in (tenancy, *members):
            self._check_exclusive(relation.person_id, relation.kind, valid_from, until, moving)
            slot = self._free_slot(relation.kind, valid_from, until, moving, taken)
            if slot is None:
                raise UnitFull(f"This unit has no free {relation.kind} places at that time")
            moved = replace(relation, slot=slot, valid_from=valid_from, valid_until=until)
            taken.append(moved)
            changes.append(Change(moved, relation))
        return self._applied(changes)

    # Helpers.

    def _check_extensible(self, tenancy: Relation, start: datetime, until: datetime) -> None:
        """`[start, until)` is the time a tenancy would gain past its current end."""
        assert tenancy.valid_until is not None  # a tenancy always ends
        if tenancy.ending_confirmed_at is not None:
            raise RelationRefused("The lease is marked as not renewing: it is not extended")
        if any(
            r.id != tenancy.id and r.valid_from >= tenancy.valid_until and r.overlaps(start, until)
            for r in self._of(RelationKind.TENANT)
        ):
            raise RelationConflict(
                "A later tenant starts before that day: change their dates first"
            )

    def _applied(self, changes: list[Change]) -> list[Change]:
        """Later decisions on this object see the changes, as they see new relations."""
        changed = {c.relation.id: c.relation for c in changes}
        self._relations = [changed.get(r.id, r) for r in self._relations]
        return changes

    def _of(self, kind: RelationKind) -> list[Relation]:
        return [r for r in self._relations if r.kind is kind]

    def _others(self, kind: RelationKind, ignore: Collection[RelationId]) -> list[Relation]:
        return [r for r in self._of(kind) if r.id not in ignore]

    def _tenancy(self, relation_id: RelationId) -> Relation:
        relation = self.get(relation_id)
        if relation.kind is not RelationKind.TENANT:
            raise RelationRefused("Only a tenancy has a lease")
        return relation

    def _tenancy_of(self, person_id: PersonId) -> Relation | None:
        tenancies = [
            r for r in self._of(RelationKind.TENANT) if r.person_id == person_id
        ]  # not ended: current or future; the earliest is the one that applies
        return min(tenancies, key=lambda r: r.valid_from, default=None)

    def _members(self, sponsor: Relation) -> list[Relation]:
        """The household members `sponsor` registered over that relation's range."""
        return [
            r
            for r in self._of(RelationKind.HOUSEHOLD)
            if r.sponsor_person_id == sponsor.person_id
            and r.overlaps(sponsor.valid_from, sponsor.valid_until)
        ]

    def _lease_range(self, start: date, end: date) -> tuple[datetime, datetime]:
        today = local_date(self._now)
        if not today <= start <= local_date(self._now + MAX_LEASE_START_AHEAD):
            raise RelationRefused(
                f"A tenancy starts today or within {MAX_LEASE_START_AHEAD.days} days"
            )
        if end < start:
            raise RelationRefused("A tenancy cannot end before it starts")
        valid_from = self._now if start == today else start_of_local_day(start)
        return valid_from, self._lease_end(end)

    def _lease_end(self, end: date) -> datetime:
        if end > local_date(self._now + MAX_LEASE_AHEAD):
            raise RelationRefused(
                f"A tenancy ends within {MAX_LEASE_AHEAD.days // 366} years from today"
            )
        return end_of_local_day(end)

    def _check_tenancy(
        self,
        valid_from: datetime,
        until: datetime,
        max_tenants: int,
        ignore: Collection[RelationId],
    ) -> None:
        """The tenant cap over the range, and the predecessors: a current tenancy that ends
        before this one starts must be marked "not renewing" (approved 2026-12-04)."""
        others = self._others(RelationKind.TENANT, ignore)
        if _most_at_once(others, valid_from, until) >= max_tenants:
            raise UnitFull(f"This unit already has {max_tenants} tenants at that time")
        for previous in others:
            assert previous.valid_until is not None  # a tenancy always ends
            if previous.ended(self._now):  # closed or cancelled in this same decision
                continue
            if previous.valid_until <= valid_from and previous.ending_confirmed_at is None:
                raise RelationConflict(
                    "The current tenant has not confirmed leaving: mark their lease as not "
                    "renewing first"
                )

    def _closed(self, relation: Relation) -> Change:
        if relation.ended(self._now):
            raise RelationRefused("The relation has already ended")
        return Change(replace(relation, valid_until=relation.closing_at(self._now)), relation)

    def _adult(self, person: Person) -> None:
        if person.is_minor:
            raise RelationRefused("A minor is only ever a household member")

    def _check_exclusive(
        self,
        person_id: PersonId,
        kind: RelationKind,
        start: datetime,
        until: datetime | None,
        ignore: Collection[RelationId] = _NONE,
    ) -> None:
        for relation in self._relations:
            if (
                relation.id in ignore
                or relation.person_id != person_id
                or not relation.overlaps(start, until)
            ):
                continue
            if relation.kind is kind:
                raise RelationConflict(f"The person is already a {kind} of this unit then")
            if relation.kind in _EXCLUSIVE[kind]:
                raise RelationConflict(
                    f"A {relation.kind} of this unit cannot also be its {kind} at the same time"
                )

    def _slot_free(
        self,
        kind: RelationKind,
        slot: int,
        start: datetime,
        until: datetime | None,
        ignore: Collection[RelationId] = _NONE,
        extra: Sequence[Relation] = (),
    ) -> bool:
        return not any(
            r.slot == slot and r.overlaps(start, until)
            for r in (*self._others(kind, ignore), *(e for e in extra if e.kind is kind))
        )

    def _free_slot(
        self,
        kind: RelationKind,
        start: datetime,
        until: datetime | None,
        ignore: Collection[RelationId] = _NONE,
        extra: Sequence[Relation] = (),
    ) -> int | None:
        return next(
            (
                s
                for s in range(1, SLOTS[kind] + 1)
                if self._slot_free(kind, s, start, until, ignore, extra)
            ),
            None,
        )

    def _start(
        self,
        person: Person,
        kind: RelationKind,
        valid_from: datetime,
        until: datetime | None,
        sponsor_id: PersonId | None,
    ) -> Relation:
        if person.community_id != self._community_id:
            raise RelationNotFound("No such person in this community")
        if kind is not RelationKind.OWNER and not self.has_owner():
            raise RelationRefused("A unit without an owner takes no new tenant or household")
        self._check_exclusive(person.id, kind, valid_from, until)
        slot = self._free_slot(kind, valid_from, until)
        if slot is None:
            limit = "owners" if kind is RelationKind.OWNER else f"{kind} places"
            raise UnitFull(f"This unit has no free {limit} at that time")
        relation = Relation(
            id=RelationId(self._new_id()),
            community_id=self._community_id,
            person_id=person.id,
            unit_id=self._unit_id,
            kind=kind,
            slot=slot,
            sponsor_person_id=sponsor_id,
            valid_from=valid_from,
            valid_until=until,
        )
        self._relations.append(relation)
        return relation


def _most_at_once(relations: Sequence[Relation], start: datetime, until: datetime | None) -> int:
    """The most of `relations` valid at the same instant within `[start, until)`."""
    events: list[tuple[datetime, int]] = []
    for r in relations:
        if r.overlaps(start, until):
            events.append((max(r.valid_from, start), 1))
            end = r.valid_until if until is None else min(r.valid_until or until, until)
            if end is not None:
                events.append((end, -1))
    most = current = 0
    for _, step in sorted(events):  # an end sorts before a start at the same instant
        current += step
        most = max(most, current)
    return most
