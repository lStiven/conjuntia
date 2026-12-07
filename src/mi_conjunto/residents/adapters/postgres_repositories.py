"""Repositories of residents on Postgres.

Row-level security is the first isolation layer; every query also filters by community, so
a missing or wrong context can never widen a result. They work inside the caller's session
and transaction and never commit.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Final

from sqlalchemy import or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from mi_conjunto.communities.api import CommunityId, UnitId, lock_unit
from mi_conjunto.residents.adapters.tables import ChangeLogRow, PersonRow, PersonUnitRow
from mi_conjunto.residents.domain.change_log import ChangeLogEntry
from mi_conjunto.residents.domain.person import Document, DocumentType, Person, PersonId
from mi_conjunto.residents.domain.relations import (
    Relation,
    RelationConflict,
    RelationId,
    RelationKind,
    UnitFull,
)

EXCLUSION_VIOLATION: Final = "23P01"


class PostgresPersonRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, person: Person) -> bool:
        statement = (
            insert(PersonRow)
            .values(
                id=person.id,
                community_id=person.community_id,
                account_id=person.account_id,
                full_name=person.full_name,
                document_type=None if person.document is None else person.document.type.value,
                document_number=None if person.document is None else person.document.number,
                is_minor=person.is_minor,
                invited_email=person.invited_email,
                created_at=person.created_at,
            )
            .on_conflict_do_nothing(constraint="uq_person_community_document")
            .returning(PersonRow.id)
        )
        return self._session.execute(statement).scalar_one_or_none() is not None

    def get(self, community_id: CommunityId, person_id: PersonId) -> Person | None:
        row = self._session.scalars(
            select(PersonRow).where(
                PersonRow.community_id == community_id, PersonRow.id == person_id
            )
        ).one_or_none()
        if row is None:
            return None
        document = (
            None
            if row.document_type is None or row.document_number is None
            else Document(DocumentType(row.document_type), row.document_number)
        )
        return Person(
            id=PersonId(row.id),
            community_id=CommunityId(row.community_id),
            full_name=row.full_name,
            document=document,
            is_minor=row.is_minor,
            invited_email=row.invited_email,
            created_at=row.created_at.astimezone(UTC),
            account_id=row.account_id,
        )


class PostgresRelationRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def lock_unit(self, community_id: CommunityId, unit_id: UnitId) -> bool:
        return lock_unit(self._session, community_id, unit_id)

    def not_ended(
        self, community_id: CommunityId, unit_id: UnitId, now: datetime
    ) -> list[Relation]:
        rows = self._session.scalars(
            select(PersonUnitRow)
            .where(
                PersonUnitRow.community_id == community_id,
                PersonUnitRow.unit_id == unit_id,
                or_(PersonUnitRow.valid_until.is_(None), PersonUnitRow.valid_until > now),
            )
            .order_by(PersonUnitRow.valid_from, PersonUnitRow.id)
        )
        return [_relation(row) for row in rows]

    def add(self, relation: Relation) -> None:
        try:
            self._session.execute(
                insert(PersonUnitRow).values(
                    id=relation.id,
                    community_id=relation.community_id,
                    person_id=relation.person_id,
                    unit_id=relation.unit_id,
                    kind=relation.kind.value,
                    slot=relation.slot,
                    sponsor_person_id=relation.sponsor_person_id,
                    valid_from=relation.valid_from,
                    valid_until=relation.valid_until,
                    ending_confirmed_at=relation.ending_confirmed_at,
                )
            )
        except IntegrityError as error:
            _refused(error)
            raise

    def save(self, relations: Sequence[Relation]) -> None:
        """The exclusions are deferred while the rows are written and checked once at the
        end, still inside this call: relations moved together may trade slots."""
        try:
            self._session.execute(text(f"SET CONSTRAINTS {_EXCLUSIONS} DEFERRED"))
            for relation in relations:
                self._session.execute(
                    update(PersonUnitRow)
                    .where(
                        PersonUnitRow.community_id == relation.community_id,
                        PersonUnitRow.id == relation.id,
                    )
                    .values(
                        slot=relation.slot,
                        valid_from=relation.valid_from,
                        valid_until=relation.valid_until,
                        ending_confirmed_at=relation.ending_confirmed_at,
                    )
                )
            self._session.execute(text(f"SET CONSTRAINTS {_EXCLUSIONS} IMMEDIATE"))
        except IntegrityError as error:
            _refused(error)
            raise


_EXCLUSIONS: Final = "residents.ex_person_unit_slot, residents.ex_person_unit_person_kind"


def _refused(error: IntegrityError) -> None:
    """The exclusion constraints are the backstop of the unit lock: their violation is the
    same refusal the domain would have given."""
    if getattr(error.orig, "sqlstate", None) != EXCLUSION_VIOLATION:
        return
    constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
    if constraint == "ex_person_unit_slot":
        raise UnitFull("This unit has no free place of that kind at that time") from error
    if constraint == "ex_person_unit_person_kind":
        raise RelationConflict("The person already holds that relation then") from error


def _relation(row: PersonUnitRow) -> Relation:
    return Relation(
        id=RelationId(row.id),
        community_id=CommunityId(row.community_id),
        person_id=PersonId(row.person_id),
        unit_id=UnitId(row.unit_id),
        kind=RelationKind(row.kind),
        slot=row.slot,
        sponsor_person_id=None
        if row.sponsor_person_id is None
        else PersonId(row.sponsor_person_id),
        valid_from=row.valid_from.astimezone(UTC),
        valid_until=None if row.valid_until is None else row.valid_until.astimezone(UTC),
        ending_confirmed_at=(
            None if row.ending_confirmed_at is None else row.ending_confirmed_at.astimezone(UTC)
        ),
    )


class PostgresChangeLog:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, entry: ChangeLogEntry) -> None:
        self._session.execute(
            insert(ChangeLogRow).values(
                id=entry.id,
                community_id=entry.community_id,
                at=entry.at,
                by_account=entry.by,
                action=entry.action.value,
                person_id=entry.person_id,
                unit_id=entry.unit_id,
                relation_id=entry.relation_id,
                kind=None if entry.kind is None else entry.kind.value,
                previous_from=entry.previous_from,
                new_from=entry.new_from,
                previous_until=entry.previous_until,
                new_until=entry.new_until,
            )
        )
