"""Repositories of residents on Postgres.

Row-level security is the first isolation layer; every query also filters by community, so
a missing or wrong context can never widen a result. They work inside the caller's session
and transaction and never commit.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import UTC, datetime, timedelta
from typing import Final
from uuid import UUID

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, aliased

from mi_conjunto.communities.api import CommunityId, UnitId, lock_unit
from mi_conjunto.residents.adapters.tables import (
    ChangeLogRow,
    MembershipRow,
    PersonRow,
    PersonUnitRow,
    RoleAssignmentRow,
    RoleChangeRow,
    RoleRow,
)
from mi_conjunto.residents.application.ports import (
    AccountAlreadyLinked,
    AssignmentConflict,
    DueNotice,
    EndedRelation,
    PersonBusy,
    PersonSummary,
    RoleBusy,
    StaffBusy,
    UnitAdult,
)
from mi_conjunto.residents.domain.actor import Standing, UnitRelation
from mi_conjunto.residents.domain.change_log import Action, ChangeLogEntry
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.person import Document, DocumentType, Person, PersonId
from mi_conjunto.residents.domain.relations import (
    Relation,
    RelationConflict,
    RelationId,
    RelationKind,
    UnitFull,
)
from mi_conjunto.residents.domain.roles import (
    ADMINISTRATOR,
    AssignmentId,
    Grantor,
    Role,
    RoleAssignment,
    RoleChange,
    RoleId,
)
from mi_conjunto.shared.api import Clock

EXCLUSION_VIOLATION: Final = "23P01"
LOCK_NOT_AVAILABLE: Final = "55P03"
ROLE_LOCK_TIMEOUT_MS: Final = 5000


class PostgresPersonRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def lock(self, community_id: CommunityId, person_id: PersonId) -> bool:
        """Locks the person's row until the transaction ends (`FOR NO KEY UPDATE`, 5 seconds,
        then `PersonBusy`): whoever counts what the person holds takes it first. `False` when
        the person is not visible in this community."""
        previous = self._session.execute(
            text("SELECT current_setting('lock_timeout')")
        ).scalar_one()
        self._session.execute(
            text("SELECT set_config('lock_timeout', :ms, true)"),
            {"ms": f"{ROLE_LOCK_TIMEOUT_MS}ms"},
        )
        try:
            found = self._session.execute(
                select(PersonRow.id)
                .where(PersonRow.community_id == community_id, PersonRow.id == person_id)
                .with_for_update(key_share=True)
            ).scalar_one_or_none()
        except OperationalError as error:
            if getattr(error.orig, "sqlstate", None) == LOCK_NOT_AVAILABLE:
                raise PersonBusy("Another change involving this person is in progress") from error
            raise
        self._session.execute(
            text("SELECT set_config('lock_timeout', :previous, true)"), {"previous": previous}
        )
        return found is not None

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
                link_on_activation=person.link_on_activation,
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
        return None if row is None else _person(row)

    def link(self, person: Person) -> bool:
        """Only a person with no account yet, and only if the account has no other person in
        the community (checked here so a refusal leaves the transaction usable; the unique
        constraint is the backstop for two linking at once)."""
        taken = select(PersonRow.id).where(
            PersonRow.community_id == person.community_id,
            PersonRow.account_id == person.account_id,
        )
        try:
            linked = self._session.execute(
                update(PersonRow)
                .where(
                    PersonRow.community_id == person.community_id,
                    PersonRow.id == person.id,
                    PersonRow.account_id.is_(None),
                    ~taken.exists(),
                )
                .values(account_id=person.account_id, invited_email=None, link_on_activation=False)
                .returning(PersonRow.id)
            )
        except IntegrityError as error:
            # Another transaction linked the account here after the check above.
            if getattr(getattr(error.orig, "diag", None), "constraint_name", None) == (
                "uq_person_community_account"
            ):
                raise AccountAlreadyLinked(
                    "That account already has a person in this community"
                ) from error
            raise
        return linked.scalar_one_or_none() is not None

    def names(
        self, community_id: CommunityId, person_ids: Collection[PersonId]
    ) -> dict[PersonId, str]:
        rows = self._session.execute(
            select(PersonRow.id, PersonRow.full_name).where(
                PersonRow.community_id == community_id, PersonRow.id.in_(person_ids)
            )
        )
        return {PersonId(person_id): name for person_id, name in rows}

    def names_by_account(
        self, community_id: CommunityId, account_ids: Collection[UUID]
    ) -> dict[UUID, str]:
        """Full name of the person each account has in the community; an account with none
        (a platform administrator) is absent."""
        rows = self._session.execute(
            select(PersonRow.account_id, PersonRow.full_name).where(
                PersonRow.community_id == community_id, PersonRow.account_id.in_(account_ids)
            )
        )
        return {account_id: name for account_id, name in rows if account_id is not None}

    def summaries(
        self, community_id: CommunityId, person_ids: Collection[PersonId]
    ) -> dict[PersonId, PersonSummary]:
        """Name, minor flag and whether there is an account, for those persons."""
        rows = self._session.execute(
            select(
                PersonRow.id, PersonRow.full_name, PersonRow.is_minor, PersonRow.account_id
            ).where(PersonRow.community_id == community_id, PersonRow.id.in_(person_ids))
        )
        return {
            PersonId(id_): PersonSummary(PersonId(id_), name, minor, account is not None)
            for id_, name, minor, account in rows
        }

    def page(
        self,
        community_id: CommunityId,
        *,
        search: str | None,
        with_account: bool | None,
        limit: int,
        offset: int,
    ) -> tuple[list[PersonSummary], int]:
        """A page of the community's persons by name, and how many match in all. `search` is a
        part of the name, matched without regard to case."""
        # Minors are never listed by name here: `count_minors` says how many there are.
        conditions = [PersonRow.community_id == community_id, PersonRow.is_minor.is_(False)]
        if search:
            escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            conditions.append(PersonRow.full_name.ilike(f"%{escaped}%", escape="\\"))
        if with_account is not None:
            conditions.append(PersonRow.account_id.is_not(None) == with_account)
        total = self._session.execute(
            select(func.count()).select_from(PersonRow).where(*conditions)
        ).scalar_one()
        rows = self._session.execute(
            select(PersonRow.id, PersonRow.full_name, PersonRow.is_minor, PersonRow.account_id)
            .where(*conditions)
            .order_by(PersonRow.full_name, PersonRow.id)
            .limit(limit)
            .offset(offset)
        )
        found = [
            PersonSummary(PersonId(id_), name, minor, account is not None)
            for id_, name, minor, account in rows
        ]
        return found, total

    def count_minors(self, community_id: CommunityId) -> int:
        """How many minors the community has registered, whoever they are."""
        return self._session.execute(
            select(func.count())
            .select_from(PersonRow)
            .where(PersonRow.community_id == community_id, PersonRow.is_minor.is_(True))
        ).scalar_one()

    def waiting_for(self, community_id: CommunityId, email: str) -> list[Person]:
        rows = self._session.scalars(
            select(PersonRow)
            .where(
                PersonRow.community_id == community_id,
                PersonRow.invited_email == email,
                PersonRow.account_id.is_(None),
                PersonRow.link_on_activation.is_(True),
            )
            .order_by(PersonRow.created_at, PersonRow.id)
        )
        return [_person(row) for row in rows]

    def vouch(self, community_id: CommunityId, person_id: PersonId) -> None:
        self._session.execute(
            update(PersonRow)
            .where(
                PersonRow.community_id == community_id,
                PersonRow.id == person_id,
                PersonRow.account_id.is_(None),
            )
            .values(link_on_activation=True)
        )


def _person(row: PersonRow) -> Person:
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
        link_on_activation=row.link_on_activation,
        created_at=row.created_at.astimezone(UTC),
        account_id=row.account_id,
    )


class PostgresMembershipRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def person_of(self, account_id: UUID, community_id: CommunityId) -> PersonId | None:
        """The account's person in the community, read through the `by_account` policy (the
        account context must be set; the community one need not be)."""
        found = self._session.execute(
            select(MembershipRow.person_id).where(
                MembershipRow.account_id == account_id,
                MembershipRow.community_id == community_id,
            )
        ).scalar_one_or_none()
        return None if found is None else PersonId(found)

    def communities_of(self, account_id: UUID) -> list[tuple[CommunityId, PersonId]]:
        """Every community the account has a person in, through the `by_account` policy (the
        account context must be set)."""
        rows = self._session.execute(
            select(MembershipRow.community_id, MembershipRow.person_id).where(
                MembershipRow.account_id == account_id
            )
        )
        return [(CommunityId(community), PersonId(person)) for community, person in rows]

    def add(self, account_id: UUID, community_id: CommunityId, person_id: PersonId) -> None:
        self._session.execute(
            insert(MembershipRow).values(
                account_id=account_id, community_id=community_id, person_id=person_id
            )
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
                        # A change of dates starts the expiry announcement over: an extension
                        # that raced the job's claim must be announced at its new end.
                        ended_published_at=None,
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

    def lock_staff(self, community_id: CommunityId) -> None:
        # A transaction advisory lock: the count and the insert run one community at a time.
        # Bounded like the role lock, so a stuck registration never holds the rest forever.
        key = f"residents.staff:{community_id}"
        previous = self._session.execute(
            text("SELECT current_setting('lock_timeout')")
        ).scalar_one()
        self._session.execute(
            text("SELECT set_config('lock_timeout', :ms, true)"),
            {"ms": f"{ROLE_LOCK_TIMEOUT_MS}ms"},
        )
        try:
            self._session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))
        except OperationalError as error:
            if getattr(error.orig, "sqlstate", None) == LOCK_NOT_AVAILABLE:
                raise StaffBusy("Another staff registration is in progress") from error
            raise
        self._session.execute(
            text("SELECT set_config('lock_timeout', :previous, true)"), {"previous": previous}
        )

    def staff_registered_since(self, community_id: CommunityId, since: datetime) -> list[datetime]:
        found = self._session.execute(
            select(ChangeLogRow.at).where(
                ChangeLogRow.community_id == community_id,
                ChangeLogRow.action == Action.STAFF_REGISTERED.value,
                ChangeLogRow.at > since,
            )
        )
        return list(found.scalars())


def _role(row: RoleRow) -> Role:
    return Role(
        id=RoleId(row.id),
        community_id=CommunityId(row.community_id),
        name=row.name,
        permissions=frozenset(Permission(p) for p in row.permissions),
        system=row.system,
    )


def _assignment(row: RoleAssignmentRow) -> RoleAssignment:
    return RoleAssignment(
        id=AssignmentId(row.id),
        community_id=CommunityId(row.community_id),
        person_id=PersonId(row.person_id),
        role_id=RoleId(row.role_id),
        granted_by=row.granted_by,
        valid_from=row.valid_from,
        valid_until=row.valid_until,
        by_platform=row.by_platform,
    )


class PostgresRoleRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, role: Role) -> bool:
        statement = (
            insert(RoleRow)
            .values(
                id=role.id,
                community_id=role.community_id,
                name=role.name,
                permissions=sorted(p.value for p in role.permissions),
                system=role.system,
            )
            .on_conflict_do_nothing()
            .returning(RoleRow.id)
        )
        return self._session.execute(statement).scalar_one_or_none() is not None

    def get(self, community_id: CommunityId, role_id: RoleId) -> Role | None:
        row = self._session.scalars(
            select(RoleRow).where(RoleRow.community_id == community_id, RoleRow.id == role_id)
        ).one_or_none()
        return None if row is None else _role(row)

    def all(self, community_id: CommunityId) -> list[Role]:
        rows = self._session.scalars(
            select(RoleRow).where(RoleRow.community_id == community_id).order_by(RoleRow.name)
        )
        return [_role(row) for row in rows]

    def by_name(self, community_id: CommunityId, name: str) -> Role | None:
        row = self._session.scalars(
            select(RoleRow).where(
                RoleRow.community_id == community_id, func.lower(RoleRow.name) == name.lower()
            )
        ).one_or_none()
        return None if row is None else _role(row)

    def set_permissions(self, role: Role) -> bool:
        updated = self._session.execute(
            update(RoleRow)
            .where(
                RoleRow.community_id == role.community_id,
                RoleRow.id == role.id,
                RoleRow.system.is_(False),
            )
            .values(permissions=sorted(p.value for p in role.permissions))
            .returning(RoleRow.id)
        ).scalar_one_or_none()
        return updated is not None

    def lock(self, community_id: CommunityId, role_id: RoleId) -> bool:
        """An advisory lock of the transaction on the community's roles, so every edit,
        assignment and ending of the community queues up, not only those of one role: a
        grantor's authority can depend on another role (an edit of it may take it away), and
        two delegates each depending on the role the other edits would both pass otherwise.
        These changes are rare. The role must exist (an edit takes no row lock: only
        `permissions` may be updated)."""
        exists = self._session.execute(
            select(RoleRow.id).where(RoleRow.community_id == community_id, RoleRow.id == role_id)
        ).scalar_one_or_none()
        if exists is None:
            return False
        previous = self._session.execute(
            text("SELECT current_setting('lock_timeout')")
        ).scalar_one()
        self._session.execute(
            text("SELECT set_config('lock_timeout', :ms, true)"),
            {"ms": f"{ROLE_LOCK_TIMEOUT_MS}ms"},
        )
        try:
            self._session.execute(
                select(
                    func.pg_advisory_xact_lock(
                        func.hashtextextended(f"residents.roles:{community_id}", 0)
                    )
                )
            )
        except OperationalError as error:
            if getattr(error.orig, "sqlstate", None) == LOCK_NOT_AVAILABLE:
                raise RoleBusy("Another change to this role is in progress") from error
            raise
        self._session.execute(
            text("SELECT set_config('lock_timeout', :previous, true)"), {"previous": previous}
        )
        return True


class PostgresRoleChangeRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, change: RoleChange) -> None:
        self._session.execute(
            insert(RoleChangeRow).values(
                id=change.id,
                community_id=change.community_id,
                role_id=change.role_id,
                previous_permissions=sorted(p.value for p in change.previous),
                new_permissions=sorted(p.value for p in change.new),
                changed_by=change.changed_by,
                changed_at=change.changed_at,
                by_platform=change.by_platform,
            )
        )

    def for_role(self, community_id: CommunityId, role_id: RoleId) -> list[RoleChange]:
        rows = self._session.scalars(
            select(RoleChangeRow)
            .where(RoleChangeRow.community_id == community_id, RoleChangeRow.role_id == role_id)
            .order_by(RoleChangeRow.changed_at.desc(), RoleChangeRow.id)
        )
        return [
            RoleChange(
                id=row.id,
                community_id=CommunityId(row.community_id),
                role_id=RoleId(row.role_id),
                previous=frozenset(Permission(p) for p in row.previous_permissions),
                new=frozenset(Permission(p) for p in row.new_permissions),
                changed_by=row.changed_by,
                changed_at=row.changed_at.astimezone(UTC),
                by_platform=row.by_platform,
            )
            for row in rows
        ]


class PostgresAssignmentRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, assignment: RoleAssignment) -> None:
        self._session.add(
            RoleAssignmentRow(
                id=assignment.id,
                community_id=assignment.community_id,
                person_id=assignment.person_id,
                role_id=assignment.role_id,
                granted_by=assignment.granted_by,
                by_platform=assignment.by_platform,
                valid_from=assignment.valid_from,
                valid_until=assignment.valid_until,
            )
        )
        try:
            self._session.flush()
        except IntegrityError as error:
            if getattr(error.orig, "sqlstate", None) != EXCLUSION_VIOLATION:
                raise
            raise AssignmentConflict("The person already holds that role then") from error

    def get(self, community_id: CommunityId, assignment_id: AssignmentId) -> RoleAssignment | None:
        row = self._session.scalars(
            select(RoleAssignmentRow).where(
                RoleAssignmentRow.community_id == community_id,
                RoleAssignmentRow.id == assignment_id,
            )
        ).one_or_none()
        return None if row is None else _assignment(row)

    def in_force(self, community_id: CommunityId, now: datetime) -> list[RoleAssignment]:
        rows = self._session.scalars(
            select(RoleAssignmentRow)
            .where(
                RoleAssignmentRow.community_id == community_id,
                RoleAssignmentRow.valid_from <= now,
                or_(RoleAssignmentRow.valid_until.is_(None), RoleAssignmentRow.valid_until > now),
            )
            .order_by(RoleAssignmentRow.valid_from, RoleAssignmentRow.id)
        )
        return [_assignment(row) for row in rows]

    def end(self, assignment: RoleAssignment, by: UUID, now: datetime) -> bool:
        ended = self._session.execute(
            update(RoleAssignmentRow)
            .where(
                RoleAssignmentRow.community_id == assignment.community_id,
                RoleAssignmentRow.id == assignment.id,
                or_(RoleAssignmentRow.valid_until.is_(None), RoleAssignmentRow.valid_until > now),
            )
            .values(valid_until=assignment.valid_until, ended_by=by)
            .returning(RoleAssignmentRow.id)
        ).scalar_one_or_none()
        return ended is not None

    def active_count(self, community_id: CommunityId, role_id: RoleId, now: datetime) -> int:
        return self._session.execute(
            select(func.count())
            .select_from(RoleAssignmentRow)
            .where(
                RoleAssignmentRow.community_id == community_id,
                RoleAssignmentRow.role_id == role_id,
                RoleAssignmentRow.valid_from <= now,
                or_(RoleAssignmentRow.valid_until.is_(None), RoleAssignmentRow.valid_until > now),
            )
        ).scalar_one()


class PostgresStandings:
    """What a person holds at an instant: their roles' permissions and their relations in
    force, read on every request (no cache). Three indexed reads."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def load(self, community_id: CommunityId, person_id: PersonId, now: datetime) -> Standing:
        granted = self._session.execute(
            select(RoleRow.permissions, RoleRow.system, RoleRow.name)
            .join(
                RoleAssignmentRow,
                (RoleAssignmentRow.community_id == RoleRow.community_id)
                & (RoleAssignmentRow.role_id == RoleRow.id),
            )
            .where(
                RoleAssignmentRow.community_id == community_id,
                RoleAssignmentRow.person_id == person_id,
                RoleAssignmentRow.valid_from <= now,
                or_(RoleAssignmentRow.valid_until.is_(None), RoleAssignmentRow.valid_until > now),
            )
        )
        held = granted.all()
        permissions = frozenset(Permission(name) for names, _, _ in held for name in names)
        administrator = any(system and name == ADMINISTRATOR for _, system, name in held)
        tenancy = aliased(PersonUnitRow)
        leased = (
            select(tenancy.id)
            .where(
                tenancy.community_id == PersonUnitRow.community_id,
                tenancy.unit_id == PersonUnitRow.unit_id,
                tenancy.kind == RelationKind.TENANT.value,
                tenancy.valid_from <= now,
                or_(tenancy.valid_until.is_(None), tenancy.valid_until > now),
            )
            .exists()
        )
        rows = self._session.execute(
            select(PersonUnitRow.unit_id, PersonUnitRow.kind, leased)
            .where(
                PersonUnitRow.community_id == community_id,
                PersonUnitRow.person_id == person_id,
                PersonUnitRow.valid_from <= now,
                or_(PersonUnitRow.valid_until.is_(None), PersonUnitRow.valid_until > now),
            )
            .order_by(PersonUnitRow.unit_id, PersonUnitRow.kind)
        )
        relations = tuple(
            UnitRelation(UnitId(unit), RelationKind(kind), is_leased)
            for unit, kind, is_leased in rows
        )
        return Standing(person_id, permissions, relations, administrator)

    def has_administrator(self, community_id: CommunityId, now: datetime) -> bool:
        """Whether someone holds the system role `administrator` in force (the platform's
        full access ends there; author, 2026-12-15)."""
        return self._session.execute(
            select(
                select(RoleAssignmentRow.id)
                .join(
                    RoleRow,
                    (RoleRow.community_id == RoleAssignmentRow.community_id)
                    & (RoleRow.id == RoleAssignmentRow.role_id),
                )
                .where(
                    RoleAssignmentRow.community_id == community_id,
                    RoleRow.system.is_(True),
                    RoleRow.name == ADMINISTRATOR,
                    RoleAssignmentRow.valid_from <= now,
                    or_(
                        RoleAssignmentRow.valid_until.is_(None),
                        RoleAssignmentRow.valid_until > now,
                    ),
                )
                .exists()
            )
        ).scalar_one()


class PostgresGrantors:
    """Reads again, inside the transaction, what a grantor holds (`GrantorSource`)."""

    def __init__(self, session: Session, clock: Clock) -> None:
        self._standings = PostgresStandings(session)
        self._clock = clock

    def current(self, community_id: CommunityId, grantor: Grantor) -> Grantor:
        if grantor.person_id is None:  # the platform holds every permission by itself
            return grantor
        standing = self._standings.load(community_id, grantor.person_id, self._clock.now())
        return Grantor(
            grantor.account_id,
            grantor.person_id,
            standing.permissions,
            standing.administrator,
            grantor.platform,
        )


_CLAIM_ENDED: Final = text(
    """
    WITH due AS (
        SELECT p.id,
               p.valid_until > p.valid_from AND (
                   p.kind = 'tenant' OR EXISTS (
                       SELECT 1 FROM residents.person_unit t
                       WHERE t.community_id = p.community_id AND t.unit_id = p.unit_id
                         AND t.person_id = p.sponsor_person_id AND t.kind = 'tenant'
                         AND t.valid_from <= p.valid_from AND t.valid_until >= p.valid_until)
               ) AS follows_tenancy
        FROM residents.person_unit p
        WHERE p.community_id = :community_id AND p.ended_published_at IS NULL
          AND p.valid_until IS NOT NULL AND p.valid_until <= :now
          AND p.kind IN ('tenant', 'household')
        ORDER BY p.valid_until, p.id
        LIMIT :limit
        FOR UPDATE OF p SKIP LOCKED
    )
    UPDATE residents.person_unit u SET ended_published_at = :now
    FROM due WHERE u.id = due.id
    RETURNING u.unit_id, u.person_id, u.valid_until, due.follows_tenancy
    """
)

_CLAIM_NOTICES: Final = text(
    """
    WITH due AS (
        SELECT id FROM residents.person_unit
        WHERE community_id = :community_id AND kind = 'tenant'
          AND valid_until > :now AND valid_until > valid_from AND valid_until <= :horizon
          AND renewal_notice_for IS DISTINCT FROM valid_until
        ORDER BY valid_until, id
        LIMIT :limit
        FOR UPDATE SKIP LOCKED
    )
    UPDATE residents.person_unit u SET renewal_notice_for = u.valid_until
    FROM due WHERE u.id = due.id
    RETURNING u.unit_id, u.person_id, u.valid_until, u.ending_confirmed_at IS NOT NULL
    """
)


class PostgresExpiry:
    """What the expiry job claims, inside one community's context. A claimed row is marked in
    the same statement, so a competing run (`SKIP LOCKED`) never announces it twice."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def claim_ended(
        self, community_id: CommunityId, now: datetime, limit: int
    ) -> list[EndedRelation]:
        rows = self._session.execute(
            _CLAIM_ENDED, {"community_id": community_id, "now": now, "limit": limit}
        )
        return [
            EndedRelation(UnitId(unit), PersonId(person), ended_at, follows)
            for unit, person, ended_at, follows in rows
        ]

    def claim_due_notices(
        self, community_id: CommunityId, now: datetime, notice: timedelta, limit: int
    ) -> list[DueNotice]:
        rows = self._session.execute(
            _CLAIM_NOTICES,
            {"community_id": community_id, "now": now, "horizon": now + notice, "limit": limit},
        ).all()
        return [
            DueNotice(
                UnitId(unit),
                PersonId(tenant),
                ends_at,
                self._owners(community_id, UnitId(unit), now),
                not_renewing,
            )
            for unit, tenant, ends_at, not_renewing in rows
        ]

    def _owners(
        self, community_id: CommunityId, unit_id: UnitId, now: datetime
    ) -> tuple[PersonId, ...]:
        owners = self._session.scalars(
            select(PersonUnitRow.person_id)
            .where(
                PersonUnitRow.community_id == community_id,
                PersonUnitRow.unit_id == unit_id,
                PersonUnitRow.kind == RelationKind.OWNER.value,
                PersonUnitRow.valid_from <= now,
                or_(PersonUnitRow.valid_until.is_(None), PersonUnitRow.valid_until > now),
            )
            .order_by(PersonUnitRow.slot)
        )
        return tuple(PersonId(owner) for owner in owners)


class PostgresAccess:
    """Questions other modules ask at request time (`residents.api`), read at the instant given
    and never cached. The session is already inside the community."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def account_of(self, community_id: CommunityId, person_id: PersonId) -> UUID | None:
        return self._session.scalar(
            select(PersonRow.account_id).where(
                PersonRow.community_id == community_id, PersonRow.id == person_id
            )
        )

    def has_relation(
        self,
        community_id: CommunityId,
        person_id: PersonId,
        unit_id: UnitId,
        at: datetime,
        kind: RelationKind | None,
    ) -> bool:
        query = select(PersonUnitRow.id).where(
            PersonUnitRow.community_id == community_id,
            PersonUnitRow.person_id == person_id,
            PersonUnitRow.unit_id == unit_id,
            PersonUnitRow.valid_from <= at,
            or_(PersonUnitRow.valid_until.is_(None), PersonUnitRow.valid_until > at),
        )
        if kind is not None:
            query = query.where(PersonUnitRow.kind == kind.value)
        return self._session.scalars(query.limit(1)).first() is not None

    def is_resident(self, community_id: CommunityId, person_id: PersonId, at: datetime) -> bool:
        """Whether the person holds any relation with any unit in force at `at`."""
        return (
            self._session.scalars(
                select(PersonUnitRow.id)
                .where(
                    PersonUnitRow.community_id == community_id,
                    PersonUnitRow.person_id == person_id,
                    PersonUnitRow.valid_from <= at,
                    or_(PersonUnitRow.valid_until.is_(None), PersonUnitRow.valid_until > at),
                )
                .limit(1)
            ).first()
            is not None
        )

    def unit_has_owner(self, community_id: CommunityId, unit_id: UnitId, at: datetime) -> bool:
        """Whether any owner relation of the unit is in force at `at`."""
        return (
            self._session.scalars(
                select(PersonUnitRow.id)
                .where(
                    PersonUnitRow.community_id == community_id,
                    PersonUnitRow.unit_id == unit_id,
                    PersonUnitRow.kind == RelationKind.OWNER.value,
                    PersonUnitRow.valid_from <= at,
                    or_(PersonUnitRow.valid_until.is_(None), PersonUnitRow.valid_until > at),
                )
                .limit(1)
            ).first()
            is not None
        )

    def titulars(self, community_id: CommunityId, unit_id: UnitId, at: datetime) -> list[PersonId]:
        """The owners and tenants of the unit at `at`, each once, in a stable order."""
        rows = self._session.scalars(
            select(PersonUnitRow.person_id)
            .where(
                PersonUnitRow.community_id == community_id,
                PersonUnitRow.unit_id == unit_id,
                PersonUnitRow.kind.in_([RelationKind.OWNER.value, RelationKind.TENANT.value]),
                PersonUnitRow.valid_from <= at,
                or_(PersonUnitRow.valid_until.is_(None), PersonUnitRow.valid_until > at),
            )
            .distinct()
            .order_by(PersonUnitRow.person_id)
        )
        return [PersonId(person) for person in rows]

    def owners(self, community_id: CommunityId, at: datetime) -> list[tuple[UnitId, PersonId]]:
        """Every (unit, owner) in force at `at`; the caller orders them."""
        rows = self._session.execute(
            select(PersonUnitRow.unit_id, PersonUnitRow.person_id).where(
                PersonUnitRow.community_id == community_id,
                PersonUnitRow.kind == RelationKind.OWNER.value,
                PersonUnitRow.valid_from <= at,
                or_(PersonUnitRow.valid_until.is_(None), PersonUnitRow.valid_until > at),
            )
        )
        return [(UnitId(unit), PersonId(person)) for unit, person in rows]

    def is_titular(
        self, community_id: CommunityId, person_id: PersonId, unit_id: UnitId, at: datetime
    ) -> bool:
        """An owner or tenant relation in force at `at` (not a household member)."""
        return self.has_relation(
            community_id, person_id, unit_id, at, RelationKind.OWNER
        ) or self.has_relation(community_id, person_id, unit_id, at, RelationKind.TENANT)

    def relation_started(
        self, community_id: CommunityId, person_id: PersonId, unit_id: UnitId, at: datetime
    ) -> datetime | None:
        """When the person's earliest relation in force with the unit began; `None` if none."""
        return self._session.scalar(
            select(func.min(PersonUnitRow.valid_from)).where(
                PersonUnitRow.community_id == community_id,
                PersonUnitRow.person_id == person_id,
                PersonUnitRow.unit_id == unit_id,
                PersonUnitRow.valid_from <= at,
                or_(PersonUnitRow.valid_until.is_(None), PersonUnitRow.valid_until > at),
            )
        )

    def adults_of_unit(
        self, community_id: CommunityId, unit_id: UnitId, at: datetime
    ) -> list[UnitAdult]:
        """The adults with a relation in force with the unit, by name, each once, and whether
        that relation is an owner's or a tenant's. Nothing else about them, and no minors."""
        titular = func.bool_or(PersonUnitRow.kind.in_([RelationKind.OWNER, RelationKind.TENANT]))
        rows = self._session.execute(
            select(PersonRow.id, PersonRow.full_name, titular)
            .join(
                PersonUnitRow,
                (PersonUnitRow.community_id == PersonRow.community_id)
                & (PersonUnitRow.person_id == PersonRow.id),
            )
            .where(
                PersonUnitRow.community_id == community_id,
                PersonUnitRow.unit_id == unit_id,
                PersonUnitRow.valid_from <= at,
                or_(PersonUnitRow.valid_until.is_(None), PersonUnitRow.valid_until > at),
                PersonRow.is_minor.is_(False),
            )
            .group_by(PersonRow.id, PersonRow.full_name)
            .order_by(PersonRow.full_name, PersonRow.id)
        )
        return [UnitAdult(PersonId(person), name, answers) for person, name, answers in rows]
