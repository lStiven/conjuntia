"""Use cases on the people of a community and their relations with units (M8.1).

Who may call each one is decided by the route's permission (M8.2); the rules that depend on
who the person is (an owner registers their tenant, an owner only extends) are the
domain's. Every change writes the change log in the caller's transaction; nothing commits
here.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from datetime import date
from uuid import UUID, uuid4

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.identity.api import Email
from mi_conjunto.residents.application.links import Links
from mi_conjunto.residents.application.ports import (
    AccountDirectory,
    ChangeLog,
    DuplicateDocument,
    Inviter,
    NothingToComplete,
    PersonRepository,
    RelationRepository,
    Rules,
    UnitNotFound,
)
from mi_conjunto.residents.domain.change_log import (
    Action,
    ChangeLogEntry,
    ChangeLogId,
    LeaseNotRenewing,
    OwnerRemoved,
    changed,
    started,
)
from mi_conjunto.residents.domain.person import (
    Document,
    DocumentType,
    InvalidPerson,
    Person,
    PersonId,
    normalize_full_name,
)
from mi_conjunto.residents.domain.relations import (
    Change,
    Relation,
    RelationId,
    RelationKind,
    RelationNotFound,
    RelationRefused,
    UnitRelations,
)
from mi_conjunto.shared.api import Clock, DomainError, EventPublisher


class People:
    def __init__(
        self,
        persons: PersonRepository,
        relations: RelationRepository,
        log: ChangeLog,
        rules: Rules,
        events: EventPublisher,
        clock: Clock,
        accounts: AccountDirectory,
        links: Links,
        new_id: Callable[[], UUID] = uuid4,
        inviter: Inviter | None = None,
    ) -> None:
        self._inviter = inviter
        self._persons = persons
        self._relations = relations
        self._log = log
        self._rules = rules
        self._events = events
        self._clock = clock
        self._accounts = accounts
        self._links = links
        self._new_id = new_id

    def register_person(
        self,
        community_id: CommunityId,
        by: UUID,
        *,
        full_name: str,
        document_type: DocumentType | None,
        document_number: str | None,
        is_minor: bool,
        email: str | None,
        link_account: bool,
    ) -> Person:
        """Raises `InvalidPerson`, `DuplicateDocument` or `AccountAlreadyLinked`. When
        `link_account` and the address has no account, an invitation goes out (the person waits).

        `link_account`: an address that already has an account links the person at once.
        Only a caller who may know whether an address has an account says `True` (`units.manage`
        or the platform): for anyone else the answer would reveal it, and would attach a
        stranger's account to this community. The person then waits for the invitation or for
        an administrator to complete the link."""
        if (document_type is None) != (document_number is None):
            raise InvalidPerson("A document has both a type and a number")
        document = (
            None
            if document_type is None or document_number is None
            else Document.parse(document_type, document_number)
        )
        try:
            address = None if email is None else Email.parse(email).value
        except DomainError as error:
            raise InvalidPerson("Not an email address") from error
        now = self._clock.now()
        person = Person(
            id=PersonId(self._new_id()),
            community_id=community_id,
            full_name=normalize_full_name(full_name),
            document=document,
            is_minor=is_minor,
            invited_email=address,
            created_at=now,
            link_on_activation=link_account,  # only staff vouch for an address
        )
        if not self._persons.add(person):
            raise DuplicateDocument("A person with that document is already registered")
        self._log.add(
            ChangeLogEntry(
                id=ChangeLogId(self._new_id()),
                community_id=community_id,
                at=now,
                by=by,
                action=Action.PERSON_REGISTERED,
                person_id=person.id,
            )
        )
        if address is None:
            return person
        self._accounts.lock(address)  # always: an activation meanwhile must see this person
        account_id = self._accounts.id_for_email(address) if link_account else None
        if account_id is not None:
            return self._links.link(person, account_id)
        if link_account and self._inviter is not None:
            # Staff (or the platform) registered an address without an account: invite it. A
            # refused invitation (another inviter's is open, or one just went out) leaves the
            # person waiting; the registration stands.
            with suppress(NothingToComplete):
                self._inviter.invite(address, person.full_name, community_id)
        return person

    def register_owner(
        self, community_id: CommunityId, unit_id: UnitId, person_id: PersonId, by: UUID
    ) -> Relation:
        unit = self._unit(community_id, unit_id)
        return self._added(unit, unit.new_owner(self._person(community_id, person_id)), by)

    def register_tenant(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        person_id: PersonId,
        *,
        owner_id: PersonId,
        start: date,
        end: date,
        by: UUID,
    ) -> Relation:
        unit = self._unit(community_id, unit_id)
        relation = unit.new_tenant(
            self._person(community_id, person_id),
            owner_id,
            start,
            end,
            self._rules(community_id).max_tenants_per_unit,
        )
        return self._added(unit, relation, by)

    def register_household(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        person_id: PersonId,
        *,
        sponsor_id: PersonId,
        by: UUID,
    ) -> Relation:
        unit = self._unit(community_id, unit_id)
        relation = unit.new_household(
            self._person(community_id, person_id),
            sponsor_id,
            self._rules(community_id).max_people_per_tenant,
        )
        return self._added(unit, relation, by)

    def close(
        self, community_id: CommunityId, unit_id: UnitId, relation_id: RelationId, by: UUID
    ) -> list[Change]:
        """Ends a relation now (cancels it if it has not started) and the household it
        sponsored. Publishes `OwnerRemoved` for an owner."""
        unit = self._unit(community_id, unit_id)
        changes = unit.close(relation_id)
        self._saved(unit, changes, Action.RELATION_CLOSED, by)
        closed = changes[0].relation
        if closed.kind is RelationKind.OWNER:
            self._events.publish(OwnerRemoved(community_id, unit_id, closed.person_id, unit.now))
        return changes

    def change_lease_end(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        relation_id: RelationId,
        *,
        end: date,
        owner_id: PersonId | None,
        by: UUID,
    ) -> list[Change]:
        """`owner_id` is the owner acting, who may only extend; `None` is the administrator
        (decided by the route's permission), who may also shorten."""
        unit = self._unit(community_id, unit_id)
        if owner_id is not None and unit.owner(owner_id) is None:
            raise RelationRefused("Only an owner of this unit changes its leases")
        changes = unit.change_lease_end(
            relation_id,
            end,
            by_owner=owner_id is not None,
            max_tenants=self._rules(community_id).max_tenants_per_unit,
        )
        self._saved(unit, changes, Action.LEASE_END_CHANGED, by)
        return changes

    def confirm_not_renewing(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        relation_id: RelationId,
        *,
        owner_id: PersonId,
        by: UUID,
    ) -> Change:
        """Only the unit's owner confirms a lease will not be renewed (approved 2026-12-04)."""
        unit = self._owned(community_id, unit_id, owner_id)
        change = unit.confirm_not_renewing(relation_id)
        self._saved(unit, [change], Action.LEASE_NOT_RENEWING, by)
        tenancy = change.relation
        assert tenancy.valid_until is not None  # a tenancy always ends
        self._events.publish(
            LeaseNotRenewing(community_id, unit_id, tenancy.person_id, tenancy.valid_until)
        )
        return change

    def change_dates(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        relation_id: RelationId,
        *,
        owner_id: PersonId,
        start: date,
        end: date | None,
        by: UUID,
    ) -> list[Change]:
        """The owner moves a tenancy that has not started (approved 2026-12-04)."""
        unit = self._owned(community_id, unit_id, owner_id)
        changes = unit.change_dates(
            relation_id, start, end, self._rules(community_id).max_tenants_per_unit
        )
        self._saved(unit, changes, Action.LEASE_DATES_CHANGED, by)
        return changes

    # Helpers.

    def _owned(
        self, community_id: CommunityId, unit_id: UnitId, owner_id: PersonId
    ) -> UnitRelations:
        unit = self._unit(community_id, unit_id)
        if unit.owner(owner_id) is None:
            raise RelationRefused("Only an owner of this unit changes its leases")
        return unit

    def _unit(self, community_id: CommunityId, unit_id: UnitId) -> UnitRelations:
        """Locks the unit, then reads its relations: every rule below decides alone."""
        if not self._relations.lock_unit(community_id, unit_id):
            raise UnitNotFound("Unit not found")
        now = self._clock.now()
        return UnitRelations(
            community_id,
            unit_id,
            self._relations.not_ended(community_id, unit_id, now),
            now,
            self._new_id,
        )

    def _person(self, community_id: CommunityId, person_id: PersonId) -> Person:
        person = self._persons.get(community_id, person_id)
        if person is None:
            raise RelationNotFound("No such person in this community")
        return person

    def _added(self, unit: UnitRelations, relation: Relation, by: UUID) -> Relation:
        """Logged at the instant the decision was taken."""
        self._relations.add(relation)
        self._log.add(started(self._new_id(), relation, unit.now, by))
        return relation

    def _saved(self, unit: UnitRelations, changes: list[Change], action: Action, by: UUID) -> None:
        """All the changes of one decision at once, logged at the instant it was taken."""
        self._relations.save([c.relation for c in changes])
        for change in changes:
            self._log.add(changed(self._new_id(), change, action, unit.now, by))
