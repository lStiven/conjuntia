"""residents' tables under row-level security, their privileges and their constraints, as the
application role (M8.1)."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import Engine, delete, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.residents.adapters.postgres_repositories import PostgresRelationRepository
from mi_conjunto.residents.adapters.tables import ChangeLogRow, PersonRow, PersonUnitRow
from mi_conjunto.residents.domain.person import PersonId
from mi_conjunto.residents.domain.relations import (
    Relation,
    RelationConflict,
    RelationId,
    RelationKind,
    UnitFull,
)
from mi_conjunto.settings import DatabaseSettings
from mi_conjunto.shared.adapters.community_context import set_community_context

from .support import ADMIN, NOW, new_community, new_unit, people, register

INSUFFICIENT_PRIVILEGE = "42501"  # also what a row-level security rejection answers


@contextmanager
def refused(sqlstate: str = INSUFFICIENT_PRIVILEGE) -> Generator[None]:
    with pytest.raises(DBAPIError) as raised:
        yield
    assert getattr(raised.value.orig, "sqlstate", None) == sqlstate


@pytest.fixture
def two(session_factory: sessionmaker[Session]) -> tuple[CommunityId, CommunityId]:
    return new_community(session_factory), new_community(session_factory, "800197268-4")


def owned_unit(
    session_factory: sessionmaker[Session], community_id: CommunityId
) -> tuple[UnitId, Relation]:
    unit = new_unit(session_factory, community_id)
    person = register(session_factory, community_id)
    with session_factory.begin() as session:
        set_community_context(session, community_id)
        return unit, people(session).register_owner(community_id, unit, person.id, ADMIN)


TABLES = (PersonRow, PersonUnitRow, ChangeLogRow)


@pytest.mark.parametrize("table", TABLES)
def test_without_context_nothing_is_seen_and_a_community_sees_only_its_own(
    session_factory: sessionmaker[Session],
    two: tuple[CommunityId, CommunityId],
    table: type[PersonRow | PersonUnitRow | ChangeLogRow],
) -> None:
    a, b = two
    owned_unit(session_factory, a)
    owned_unit(session_factory, b)
    with session_factory() as session:
        assert session.scalars(select(table.community_id)).all() == []
        set_community_context(session, a)
        assert set(session.scalars(select(table.community_id))) == {a}  # no filter but RLS


def test_rows_for_another_community_cannot_be_written(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, b = two
    with session_factory.begin() as session, refused():
        set_community_context(session, a)
        session.execute(
            PersonRow.__table__.insert().values(
                id=uuid4(),
                community_id=b,
                full_name="Eva",
                document_type="CC",
                document_number="123456",
                is_minor=False,
                invited_email="eva@example.com",
                created_at=NOW,
            )
        )
    _, ownership = owned_unit(session_factory, a)
    with session_factory.begin() as session, refused():
        set_community_context(session, a)
        session.execute(
            update(PersonUnitRow).where(PersonUnitRow.id == ownership.id).values(community_id=b)
        )


def test_a_relation_cannot_point_at_a_person_of_another_community(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, b = two
    unit = new_unit(session_factory, a)
    stranger = register(session_factory, b)
    relation = Relation(
        id=RelationId(uuid4()),
        community_id=a,
        person_id=stranger.id,
        unit_id=unit,
        kind=RelationKind.OWNER,
        slot=1,
        sponsor_person_id=None,
        valid_from=NOW,
        valid_until=None,
    )
    with (
        session_factory.begin() as session,
        pytest.raises(IntegrityError, match="fk_person_unit_person"),
    ):
        set_community_context(session, a)
        PostgresRelationRepository(session).add(relation)


@pytest.mark.parametrize("table", [PersonRow, PersonUnitRow, ChangeLogRow])
def test_history_is_never_deleted(
    session_factory: sessionmaker[Session],
    two: tuple[CommunityId, CommunityId],
    table: type[PersonRow | PersonUnitRow | ChangeLogRow],
) -> None:
    a, _ = two
    owned_unit(session_factory, a)
    with session_factory.begin() as session, refused():
        set_community_context(session, a)
        session.execute(delete(table))


def test_the_change_log_is_never_rewritten(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, _ = two
    owned_unit(session_factory, a)
    with session_factory.begin() as session, refused():
        set_community_context(session, a)
        session.execute(update(ChangeLogRow).values(by_account=uuid4()))


def test_the_database_refuses_two_relations_in_one_slot_or_one_role_twice(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    """The backstop of the unit lock, through the repository's translation."""
    a, _ = two
    unit, ownership = owned_unit(session_factory, a)
    other = register(session_factory, a)

    def insert(person_id: PersonId, slot: int) -> None:
        with session_factory.begin() as session:
            set_community_context(session, a)
            PostgresRelationRepository(session).add(
                Relation(
                    id=RelationId(uuid4()),
                    community_id=a,
                    person_id=person_id,
                    unit_id=unit,
                    kind=RelationKind.OWNER,
                    slot=slot,
                    sponsor_person_id=None,
                    valid_from=NOW + timedelta(days=1),
                    valid_until=None,
                )
            )

    with pytest.raises(UnitFull):
        insert(other.id, ownership.slot)
    with pytest.raises(RelationConflict):
        insert(ownership.person_id, 2)
    insert(other.id, 2)  # another slot, another person: accepted


def test_a_cancelled_relation_holds_no_slot_in_the_database(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, _ = two
    unit, ownership = owned_unit(session_factory, a)
    with session_factory.begin() as session:
        set_community_context(session, a)
        PostgresRelationRepository(session).save(
            [replace(ownership, valid_until=ownership.valid_from)]
        )
    newcomer = register(session_factory, a)
    with session_factory.begin() as session:
        set_community_context(session, a)
        assert people(session).register_owner(a, unit, newcomer.id, ADMIN).slot == 1


def _two_household_members(
    session_factory: sessionmaker[Session], community_id: CommunityId
) -> tuple[Relation, Relation]:
    unit, ownership = owned_unit(session_factory, community_id)
    first = register(session_factory, community_id, minor=True)
    second = register(session_factory, community_id, minor=True)
    with session_factory.begin() as session:
        set_community_context(session, community_id)
        use = people(session)
        sponsor = ownership.person_id
        return (
            use.register_household(community_id, unit, first.id, sponsor_id=sponsor, by=ADMIN),
            use.register_household(community_id, unit, second.id, sponsor_id=sponsor, by=ADMIN),
        )


def test_relations_saved_together_may_trade_slots(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    """Moving a tenancy rewrites its household one row at a time; with the exclusions
    checked per row, a member taking a slot another member is about to leave was refused."""
    a, _ = two
    first, second = _two_household_members(session_factory, a)
    with session_factory.begin() as session:
        set_community_context(session, a)
        PostgresRelationRepository(session).save(
            [replace(first, slot=second.slot), replace(second, slot=first.slot)]
        )
    with session_factory() as session:
        set_community_context(session, a)
        slots = {
            row.id: row.slot
            for row in session.execute(
                select(PersonUnitRow.id, PersonUnitRow.slot).where(
                    PersonUnitRow.id.in_([first.id, second.id])
                )
            )
        }
    assert slots == {first.id: second.slot, second.id: first.slot}


def test_a_real_clash_saved_together_is_still_refused(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, _ = two
    first, second = _two_household_members(session_factory, a)
    with session_factory.begin() as session, pytest.raises(UnitFull):
        set_community_context(session, a)
        PostgresRelationRepository(session).save([replace(second, slot=first.slot)])


def test_only_a_tenancy_carries_the_not_renewing_mark(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, _ = two
    _, ownership = owned_unit(session_factory, a)
    with (
        session_factory.begin() as session,
        pytest.raises(IntegrityError, match="ck_person_unit_renewal_mark_tenancy_only"),
    ):
        set_community_context(session, a)
        session.execute(
            update(PersonUnitRow)
            .where(PersonUnitRow.id == ownership.id)
            .values(ending_confirmed_at=NOW)
        )


@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        ({"is_minor": True}, "ck_person_minor_has_no_account"),
        ({"document_type": "XX"}, "ck_person_document_type_known"),
        ({"document_number": "12.345"}, "ck_person_document_number_format"),
        ({"invited_email": "Eva@example.com"}, "ck_person_invited_email_normalized"),
        ({"document_type": None, "document_number": None}, "ck_person_adult_has_document"),
        ({"invited_email": None}, "ck_person_adult_reachable"),
        ({"full_name": " Eva"}, "ck_person_full_name_not_blank"),
    ],
)
def test_the_database_repeats_the_persons_invariants(
    session_factory: sessionmaker[Session],
    two: tuple[CommunityId, CommunityId],
    values: dict[str, object],
    constraint: str,
) -> None:
    a, _ = two
    row = {
        "id": uuid4(),
        "community_id": a,
        "full_name": "Eva",
        "document_type": "CC",
        "document_number": "123456",
        "is_minor": False,
        "invited_email": "eva@example.com",
        "created_at": NOW,
    }
    with session_factory.begin() as session, pytest.raises(IntegrityError, match=constraint):
        set_community_context(session, a)
        session.execute(PersonRow.__table__.insert().values({**row, **values}))


GRANTS_SQL = Path(__file__).resolve().parents[3] / "scripts" / "app-role-grants.sql"


def test_running_the_grants_again_does_not_restore_what_was_revoked(
    owner_engine: Engine, session_factory: sessionmaker[Session]
) -> None:
    app_role = DatabaseSettings().sqlalchemy_app_url().username
    with owner_engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('app.role_name', :name, true)"), {"name": app_role}
        )
        connection.connection.cursor().execute(GRANTS_SQL.read_text(encoding="utf-8"))
        privileges = {
            (table, privilege): connection.scalar(
                text("SELECT has_table_privilege(:role, :table, :p)"),
                {"role": app_role, "table": f"residents.{table}", "p": privilege},
            )
            for table in ("person", "person_unit", "change_log")
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE")
        }
    allowed = {key for key, granted in privileges.items() if granted}
    assert allowed == {
        ("person", "SELECT"),
        ("person", "INSERT"),
        ("person", "UPDATE"),
        ("person_unit", "SELECT"),
        ("person_unit", "INSERT"),
        ("person_unit", "UPDATE"),
        ("change_log", "SELECT"),
        ("change_log", "INSERT"),
    }


def test_btree_gist_is_installed_by_the_migration(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    """The extension the exclusions need is installed."""
    with session_factory() as session:
        assert (
            session.scalar(text("SELECT count(*) FROM pg_extension WHERE extname = 'btree_gist'"))
            == 1
        )
