"""The use cases of residents against PostgreSQL, as the application role (M8.1)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_rules_repository import PostgresRulesRepository
from mi_conjunto.communities.adapters.postgres_unit_repository import PostgresUnitRepository
from mi_conjunto.communities.api import CommunityId, UnitBusy, UnitId
from mi_conjunto.communities.domain.rules import RuleName
from mi_conjunto.residents.adapters.postgres_repositories import (
    PostgresPersonRepository,
    PostgresRelationRepository,
)
from mi_conjunto.residents.adapters.tables import ChangeLogRow, PersonRow
from mi_conjunto.residents.api import OwnerRemoved  # as the modules that react import it
from mi_conjunto.residents.application.ports import DuplicateDocument, UnitNotFound
from mi_conjunto.residents.domain.change_log import Action
from mi_conjunto.residents.domain.person import DocumentType, InvalidPerson
from mi_conjunto.residents.domain.relations import (
    RelationConflict,
    RelationKind,
    RelationNotFound,
    RelationRefused,
    UnitFull,
)
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock, end_of_local_day, local_date, start_of_local_day

from .support import ADMIN, NOW, Published, new_community, new_unit, people, register

TODAY = local_date(NOW)


@pytest.fixture
def community(session_factory: sessionmaker[Session]) -> CommunityId:
    return new_community(session_factory)


@pytest.fixture
def unit(session_factory: sessionmaker[Session], community: CommunityId) -> UnitId:
    return new_unit(session_factory, community)


def actions(session_factory: sessionmaker[Session], community_id: CommunityId) -> list[str]:
    with session_factory() as session:
        set_community_context(session, community_id)
        return list(
            session.scalars(
                select(ChangeLogRow.action)
                .where(ChangeLogRow.community_id == community_id)
                .order_by(ChangeLogRow.at, ChangeLogRow.action)
            )
        )


# Persons.


def test_a_person_is_stored_normalized_and_logged(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    with session_factory.begin() as session:
        set_community_context(session, community)
        person = people(session).register_person(
            community,
            ADMIN,
            full_name="  Ana   Gómez ",
            document_type=DocumentType.CC,
            document_number="1.234.567",
            is_minor=False,
            email=" Ana@Example.COM ",
            link_account=True,
        )
    with session_factory() as session:
        set_community_context(session, community)
        stored = PostgresPersonRepository(session).get(community, person.id)
    assert stored == person
    assert stored is not None and stored.full_name == "Ana Gómez"
    assert stored.document is not None and stored.document.number == "1234567"
    assert stored.invited_email == "ana@example.com"
    assert actions(session_factory, community) == [Action.PERSON_REGISTERED]


def test_a_document_is_registered_once_per_community(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    def add(target: CommunityId) -> None:
        with session_factory.begin() as session:
            set_community_context(session, target)
            people(session).register_person(
                target,
                ADMIN,
                full_name="Ana",
                document_type=DocumentType.CC,
                document_number="1234567",
                is_minor=False,
                email="ana@example.com",
                link_account=True,
            )

    add(community)
    with pytest.raises(DuplicateDocument):
        add(community)
    add(new_community(session_factory, "800197268-4"))  # another community may have it


@pytest.mark.parametrize(
    ("document_type", "number", "email", "minor", "message"),
    [
        (DocumentType.CC, None, "a@example.com", False, "both a type and a number"),
        (None, "123456", "a@example.com", False, "both a type and a number"),
        (DocumentType.CC, "123456", "not an address", False, "Not an email"),
        (None, None, "a@example.com", False, "identity document"),
        (DocumentType.CC, "123456", None, False, "email"),
        (None, None, "a@example.com", True, "minor has no account"),
        (DocumentType.CC, "12", "a@example.com", False, "3 to 20"),
    ],
)
def test_invalid_persons_are_refused_before_any_sql(
    session_factory: sessionmaker[Session],
    community: CommunityId,
    document_type: DocumentType | None,
    number: str | None,
    email: str | None,
    minor: bool,
    message: str,
) -> None:
    with session_factory.begin() as session, pytest.raises(InvalidPerson, match=message):
        set_community_context(session, community)
        people(session).register_person(
            community,
            ADMIN,
            full_name="Ana",
            document_type=document_type,
            document_number=number,
            is_minor=minor,
            email=email,
            link_account=True,
        )
    with session_factory() as session:
        set_community_context(session, community)
        assert session.scalars(select(PersonRow)).all() == []


# Relations.


def test_owner_tenant_and_household_are_stored_and_logged(
    session_factory: sessionmaker[Session], community: CommunityId, unit: UnitId
) -> None:
    owner, tenant, child = (
        register(session_factory, community),
        register(session_factory, community),
        register(session_factory, community, minor=True),
    )
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session)
        use.register_owner(community, unit, owner.id, ADMIN)
        tenancy = use.register_tenant(
            community,
            unit,
            tenant.id,
            owner_id=owner.id,
            start=TODAY + timedelta(days=3),
            end=TODAY + timedelta(days=60),
            by=ADMIN,
        )
        member = use.register_household(community, unit, child.id, sponsor_id=tenant.id, by=ADMIN)
    with session_factory() as session:
        set_community_context(session, community)
        stored = PostgresRelationRepository(session).not_ended(community, unit, NOW)
    assert {(r.kind, r.person_id) for r in stored} == {
        (RelationKind.OWNER, owner.id),
        (RelationKind.TENANT, tenant.id),
        (RelationKind.HOUSEHOLD, child.id),
    }
    assert tenancy.valid_from == start_of_local_day(TODAY + timedelta(days=3))
    assert member.valid_until == tenancy.valid_until == end_of_local_day(TODAY + timedelta(days=60))
    assert actions(session_factory, community).count(Action.RELATION_STARTED) == 3


def test_a_unit_of_another_community_is_not_found(
    session_factory: sessionmaker[Session], community: CommunityId
) -> None:
    other = new_community(session_factory, "800197268-4")
    foreign_unit = new_unit(session_factory, other)
    person = register(session_factory, community)
    with session_factory.begin() as session, pytest.raises(UnitNotFound):
        set_community_context(session, community)
        people(session).register_owner(community, foreign_unit, person.id, ADMIN)


def test_a_person_of_another_community_is_not_found(
    session_factory: sessionmaker[Session], community: CommunityId, unit: UnitId
) -> None:
    stranger = register(session_factory, new_community(session_factory, "800197268-4"))
    with session_factory.begin() as session, pytest.raises(RelationNotFound):
        set_community_context(session, community)
        people(session).register_owner(community, unit, stranger.id, ADMIN)


def test_closing_an_owner_closes_their_household_and_publishes_owner_removed(
    session_factory: sessionmaker[Session], community: CommunityId, unit: UnitId
) -> None:
    owner, child = (
        register(session_factory, community),
        register(session_factory, community, minor=True),
    )
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session)
        ownership = use.register_owner(community, unit, owner.id, ADMIN)
        use.register_household(community, unit, child.id, sponsor_id=owner.id, by=ADMIN)
    later = NOW + timedelta(days=1)
    events = Published()
    with session_factory.begin() as session:
        set_community_context(session, community)
        changes = people(session, ManualClock(later), events).close(
            community, unit, ownership.id, ADMIN
        )
    assert len(changes) == 2
    assert events.events == [OwnerRemoved(community, unit, owner.id, later)]
    with session_factory() as session:
        set_community_context(session, community)
        assert PostgresRelationRepository(session).not_ended(community, unit, later) == []
        # Closed, not deleted: the history is still there.
        assert len(PostgresRelationRepository(session).not_ended(community, unit, NOW)) == 2
    assert actions(session_factory, community).count(Action.RELATION_CLOSED) == 2


def test_cancelling_a_future_tenancy_is_logged_as_cancelled(
    session_factory: sessionmaker[Session], community: CommunityId, unit: UnitId
) -> None:
    owner, tenant = register(session_factory, community), register(session_factory, community)
    events = Published()
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session, events=events)
        use.register_owner(community, unit, owner.id, ADMIN)
        tenancy = use.register_tenant(
            community,
            unit,
            tenant.id,
            owner_id=owner.id,
            start=TODAY + timedelta(days=10),
            end=TODAY + timedelta(days=40),
            by=ADMIN,
        )
        [change] = use.close(community, unit, tenancy.id, ADMIN)
    assert change.relation.cancelled
    assert events.events == []  # only an owner's removal is an event
    assert Action.RELATION_CANCELLED in actions(session_factory, community)


def test_the_lease_end_moves_with_its_household(
    session_factory: sessionmaker[Session], community: CommunityId, unit: UnitId
) -> None:
    owner, tenant = register(session_factory, community), register(session_factory, community)
    child = register(session_factory, community, minor=True)
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session)
        use.register_owner(community, unit, owner.id, ADMIN)
        tenancy = use.register_tenant(
            community,
            unit,
            tenant.id,
            owner_id=owner.id,
            start=TODAY,
            end=TODAY + timedelta(days=30),
            by=ADMIN,
        )
        use.register_household(community, unit, child.id, sponsor_id=tenant.id, by=ADMIN)
        use.change_lease_end(
            community, unit, tenancy.id, end=TODAY + timedelta(days=90), owner_id=owner.id, by=ADMIN
        )
    with session_factory() as session:
        set_community_context(session, community)
        stored = PostgresRelationRepository(session).not_ended(community, unit, NOW)
    ends = {r.kind: r.valid_until for r in stored if r.kind is not RelationKind.OWNER}
    assert ends == {
        RelationKind.TENANT: end_of_local_day(TODAY + timedelta(days=90)),
        RelationKind.HOUSEHOLD: end_of_local_day(TODAY + timedelta(days=90)),
    }
    assert actions(session_factory, community).count(Action.LEASE_END_CHANGED) == 2


def test_only_an_owner_of_the_unit_changes_a_lease(
    session_factory: sessionmaker[Session], community: CommunityId, unit: UnitId
) -> None:
    owner, tenant = register(session_factory, community), register(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session)
        use.register_owner(community, unit, owner.id, ADMIN)
        tenancy = use.register_tenant(
            community,
            unit,
            tenant.id,
            owner_id=owner.id,
            start=TODAY,
            end=TODAY + timedelta(days=30),
            by=ADMIN,
        )
    with session_factory.begin() as session, pytest.raises(RelationRefused, match="Only an owner"):
        set_community_context(session, community)
        people(session).change_lease_end(
            community,
            unit,
            tenancy.id,
            end=TODAY + timedelta(days=60),
            owner_id=tenant.id,
            by=ADMIN,
        )


def test_not_renewing_lets_a_successor_in_and_a_late_successor_moves_their_dates(
    session_factory: sessionmaker[Session], community: CommunityId, unit: UnitId
) -> None:
    """Approved 2026-12-04: the owner marks the lease "not renewing", registers the next
    tenant after it, and moves that tenant's dates when they are late. Stored and logged."""
    owner, outgoing, incoming = (register(session_factory, community) for _ in range(3))
    child = register(session_factory, community, minor=True)
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session)
        use.register_owner(community, unit, owner.id, ADMIN)
        current = use.register_tenant(
            community,
            unit,
            outgoing.id,
            owner_id=owner.id,
            start=TODAY,
            end=TODAY + timedelta(days=30),
            by=ADMIN,
        )
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session)
        with pytest.raises(RelationConflict, match="has not confirmed leaving"):
            use.register_tenant(
                community,
                unit,
                incoming.id,
                owner_id=owner.id,
                start=TODAY + timedelta(days=31),
                end=TODAY + timedelta(days=90),
                by=ADMIN,
            )
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session)
        marked = use.confirm_not_renewing(community, unit, current.id, owner_id=owner.id, by=ADMIN)
        successor = use.register_tenant(
            community,
            unit,
            incoming.id,
            owner_id=owner.id,
            start=TODAY + timedelta(days=31),
            end=TODAY + timedelta(days=90),
            by=ADMIN,
        )
        use.register_household(community, unit, child.id, sponsor_id=incoming.id, by=ADMIN)
    with session_factory.begin() as session:
        set_community_context(session, community)
        moved = people(session).change_dates(
            community,
            unit,
            successor.id,
            owner_id=owner.id,
            start=TODAY + timedelta(days=40),
            end=None,
            by=ADMIN,
        )
    with session_factory() as session:
        set_community_context(session, community)
        stored = {
            r.id: r for r in PostgresRelationRepository(session).not_ended(community, unit, NOW)
        }
        logged = session.execute(
            select(ChangeLogRow.action, ChangeLogRow.previous_from, ChangeLogRow.new_from).where(
                ChangeLogRow.action == Action.LEASE_DATES_CHANGED
            )
        ).all()
    assert stored[current.id].ending_confirmed_at == marked.relation.ending_confirmed_at == NOW
    new_start = start_of_local_day(TODAY + timedelta(days=40))
    assert [c.relation.valid_from for c in moved] == [new_start, new_start]  # household follows
    assert all(stored[c.relation.id].valid_from == new_start for c in moved)
    assert stored[successor.id].valid_until == successor.valid_until  # the end stays
    assert {(row.previous_from, row.new_from) for row in logged} == {
        (start_of_local_day(TODAY + timedelta(days=31)), new_start)
    }
    assert len(logged) == 2
    assert actions(session_factory, community).count(Action.LEASE_NOT_RENEWING) == 1


def test_only_an_owner_of_the_unit_marks_or_moves_a_lease(
    session_factory: sessionmaker[Session], community: CommunityId, unit: UnitId
) -> None:
    owner, tenant = register(session_factory, community), register(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session)
        use.register_owner(community, unit, owner.id, ADMIN)
        tenancy = use.register_tenant(
            community,
            unit,
            tenant.id,
            owner_id=owner.id,
            start=TODAY + timedelta(days=5),
            end=TODAY + timedelta(days=30),
            by=ADMIN,
        )
    with session_factory.begin() as session, pytest.raises(RelationRefused, match="Only an owner"):
        set_community_context(session, community)
        people(session).confirm_not_renewing(
            community, unit, tenancy.id, owner_id=tenant.id, by=ADMIN
        )
    with session_factory.begin() as session, pytest.raises(RelationRefused, match="Only an owner"):
        set_community_context(session, community)
        people(session).change_dates(
            community,
            unit,
            tenancy.id,
            owner_id=tenant.id,
            start=TODAY + timedelta(days=6),
            end=None,
            by=ADMIN,
        )


def test_the_tenant_cap_is_the_communitys_rule(
    session_factory: sessionmaker[Session], community: CommunityId, unit: UnitId
) -> None:
    with session_factory.begin() as session:
        set_community_context(session, community)
        rules = PostgresRulesRepository(session)
        rules.save(community, rules.lock(community).with_values({RuleName.MAX_TENANTS_PER_UNIT: 1}))
    owner = register(session_factory, community)
    first, second = register(session_factory, community), register(session_factory, community)
    with session_factory.begin() as session:
        set_community_context(session, community)
        use = people(session)
        use.register_owner(community, unit, owner.id, ADMIN)
        use.register_tenant(
            community,
            unit,
            first.id,
            owner_id=owner.id,
            start=TODAY,
            end=TODAY + timedelta(days=30),
            by=ADMIN,
        )
    with session_factory.begin() as session, pytest.raises(UnitFull, match="1 tenants"):
        set_community_context(session, community)
        people(session).register_tenant(
            community,
            unit,
            second.id,
            owner_id=owner.id,
            start=TODAY,
            end=TODAY + timedelta(days=30),
            by=ADMIN,
        )


def test_a_unit_held_by_another_transaction_answers_busy_after_the_timeout(
    session_factory: sessionmaker[Session], community: CommunityId, unit: UnitId
) -> None:
    with session_factory() as holder:
        set_community_context(holder, community)
        assert PostgresUnitRepository(holder).lock(community, unit)
        with session_factory() as waiter, pytest.raises(UnitBusy):
            set_community_context(waiter, community)
            PostgresUnitRepository(waiter).lock(community, unit, timeout_ms=100)
        holder.rollback()


def test_the_lock_restores_the_transactions_own_lock_timeout(
    session_factory: sessionmaker[Session], community: CommunityId, unit: UnitId
) -> None:
    with session_factory() as session:
        set_community_context(session, community)
        session.execute(text("SELECT set_config('lock_timeout', '1234ms', true)"))
        assert PostgresUnitRepository(session).lock(community, unit, timeout_ms=100)
        assert session.scalar(text("SELECT current_setting('lock_timeout')")) == "1234ms"
        session.rollback()
