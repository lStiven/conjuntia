"""Shared setup of residents' integration tests: a community, a unit and the use cases wired
to PostgreSQL, as the application role."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_repository import PostgresCommunityRepository
from mi_conjunto.communities.adapters.postgres_unit_repository import PostgresUnitRepository
from mi_conjunto.communities.api import CommunityId, UnitId, community_rules
from mi_conjunto.communities.domain.community import Community
from mi_conjunto.communities.domain.nit import Nit
from mi_conjunto.communities.domain.unit import Unit
from mi_conjunto.residents.adapters.accounts import IdentityAccounts
from mi_conjunto.residents.adapters.postgres_repositories import (
    PostgresAssignmentRepository,
    PostgresChangeLog,
    PostgresMembershipRepository,
    PostgresPersonRepository,
    PostgresRelationRepository,
    PostgresRoleRepository,
)
from mi_conjunto.residents.application.links import Links
from mi_conjunto.residents.application.people import People
from mi_conjunto.residents.application.roles import Roles
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.person import Document, DocumentType, Person, PersonId
from mi_conjunto.residents.domain.roles import Grantor
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import Clock, ManualClock

# 10:00 in Bogotá on 2 March 2026.
NOW = datetime(2026, 3, 2, 15, tzinfo=UTC)
ADMIN = UUID(int=1)  # the acting account in the change log
# A platform administrator granting roles: no person, every permission.
GRANTOR = Grantor(ADMIN, None, frozenset(Permission), True)


class Published:
    """An `EventPublisher` that only remembers what was published."""

    def __init__(self) -> None:
        self.events: list[object] = []

    def publish(self, event: object) -> None:
        self.events.append(event)


def new_community(session_factory: sessionmaker[Session], nit: str = "900123456-8") -> CommunityId:
    community = Community.register(
        id=CommunityId(uuid4()),
        name="Torres",
        nit=Nit.parse(nit),
        city="Bogotá",
        address="Calle 1",
        now=NOW,
    )
    with session_factory.begin() as session:
        assert PostgresCommunityRepository(session).add(community)
    return community.id


def new_unit(
    session_factory: sessionmaker[Session], community_id: CommunityId, number: str = "101"
) -> UnitId:
    unit = Unit(
        id=UnitId(uuid4()),
        community_id=community_id,
        tower="A",
        number=number,
        coefficient=Decimal("1.5"),
        created_at=NOW,
    )
    with session_factory.begin() as session:
        set_community_context(session, community_id)
        assert PostgresUnitRepository(session).add(unit)
    return unit.id


def people(
    session: Session,
    clock: Clock | None = None,
    events: Published | None = None,
    relations: PostgresRelationRepository | None = None,
) -> People:
    persons = PostgresPersonRepository(session)
    return People(
        persons,
        relations or PostgresRelationRepository(session),
        PostgresChangeLog(session),
        lambda community_id: community_rules(session, community_id),
        events or Published(),
        clock or ManualClock(NOW),
        IdentityAccounts(session),
        Links(persons, PostgresMembershipRepository(session)),
    )


_documents = iter(range(10_000_000, 99_999_999))


def register(
    session_factory: sessionmaker[Session],
    community_id: CommunityId,
    *,
    minor: bool = False,
    name: str = "Ana Gómez",
) -> Person:
    with session_factory.begin() as session:
        set_community_context(session, community_id)
        return people(session).register_person(
            community_id,
            ADMIN,
            full_name=name,
            document_type=None if minor else DocumentType.CC,
            document_number=None if minor else str(next(_documents)),
            is_minor=minor,
            email=None if minor else f"p{uuid4().hex[:8]}@example.com",
        )


def roles(session: Session, clock: Clock | None = None) -> Roles:
    return Roles(
        PostgresPersonRepository(session),
        PostgresRoleRepository(session),
        PostgresAssignmentRepository(session),
        clock or ManualClock(NOW),
    )


def linked(session_factory: sessionmaker[Session], community_id: CommunityId) -> Person:
    """An adult already linked to an account (the linking itself comes with M8.2's second
    slice), so they may hold a role."""
    person = Person(
        id=PersonId(uuid4()),
        community_id=community_id,
        full_name="Ana Gómez",
        document=Document(DocumentType.CC, str(next(_documents))),
        is_minor=False,
        invited_email=None,
        created_at=NOW,
        account_id=uuid4(),
    )
    with session_factory.begin() as session:
        set_community_context(session, community_id)
        assert PostgresPersonRepository(session).add(person)
    return person
