"""PostgreSQL and the other modules' `api.py`, as the ports of the assemblies use cases."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any, Final
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Integer,
    String,
    Uuid,
    and_,
    exists,
    func,
    literal,
    or_,
    select,
    text,
    true,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from mi_conjunto.account_status.api import in_good_standing
from mi_conjunto.assemblies.adapters.tables import (
    AssemblyRow,
    AssemblyUnitRow,
    AttendanceRow,
    MinutesRow,
    ParticipationRow,
    ProxyCodeRow,
    ProxyRow,
    QuestionRow,
    TallyRow,
    VoteRow,
)
from mi_conjunto.assemblies.application.jobkinds import GENERATE_MINUTES
from mi_conjunto.assemblies.application.ports import HolderBusy, UnitInUse
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId, AssemblyStatus
from mi_conjunto.assemblies.domain.attendance import Attendance, AttendanceId, Method
from mi_conjunto.assemblies.domain.minutes import MinutesId, StoredMinutes
from mi_conjunto.assemblies.domain.opening import UnitCopy
from mi_conjunto.assemblies.domain.proxy import Proxy, ProxyId, ProxyStatus
from mi_conjunto.assemblies.domain.question import (
    Ballot,
    Majority,
    Question,
    QuestionId,
    QuestionStatus,
)
from mi_conjunto.assemblies.domain.result import OptionTotal
from mi_conjunto.assemblies.domain.vote import UnitStanding, VoteOption
from mi_conjunto.communities.api import (
    CommunityId,
    CommunityRules,
    UnitBusy,
    UnitId,
    community_names,
    community_rules,
    community_unit_coefficients,
    community_unit_labels,
    lock_unit,
    unit_coefficients,
    unit_labels,
)
from mi_conjunto.notifications.api import notify
from mi_conjunto.residents.api import (
    PersonBusy,
    PersonId,
    account_of,
    audience,
    has_unit_access,
    is_owner,
    is_resident,
    lock_person,
    names_of_persons,
    relation_started,
    unit_has_owner,
)
from mi_conjunto.shared.api import Clock, enqueue_job

UNIQUE_VIOLATION: Final = "23505"
CODE_TAKEN: Final = "uq_proxy_code_community_id_code"


def _assembly(row: AssemblyRow) -> Assembly:
    return Assembly(
        id=AssemblyId(row.id),
        community_id=CommunityId(row.community_id),
        title=row.title,
        location=row.location,
        scheduled_at=row.scheduled_at,
        status=AssemblyStatus(row.status),
        convened_by=row.convened_by,
        created_at=row.created_at,
        notice_queued_at=row.notice_queued_at,
        whatsapp_text=row.whatsapp_text,
        idempotency_key=row.idempotency_key,
        opened_at=row.opened_at,
        rules=row.rules,
        attendance_seed=row.attendance_seed,
        units_confirmed=row.units_confirmed,
        coefficient_total=row.coefficient_total,
        closed_at=row.closed_at,
    )


class PostgresAssemblyRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, assembly: Assembly) -> bool:
        inserted = self._session.scalar(
            insert(AssemblyRow)
            .values(
                id=assembly.id,
                community_id=assembly.community_id,
                title=assembly.title,
                location=assembly.location,
                scheduled_at=assembly.scheduled_at,
                status=assembly.status.value,
                convened_by=assembly.convened_by,
                created_at=assembly.created_at,
                notice_queued_at=assembly.notice_queued_at,
                whatsapp_text=assembly.whatsapp_text,
                idempotency_key=assembly.idempotency_key,
            )
            .on_conflict_do_nothing(
                index_elements=["community_id", "idempotency_key"],
                index_where=AssemblyRow.idempotency_key.is_not(None),
            )
            .returning(AssemblyRow.id)
        )
        return inserted is not None

    def by_key(self, community_id: CommunityId, key: str) -> Assembly | None:
        row = self._session.scalars(
            select(AssemblyRow).where(
                AssemblyRow.community_id == community_id, AssemblyRow.idempotency_key == key
            )
        ).one_or_none()
        return None if row is None else _assembly(row)

    def get(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly | None:
        row = self._session.scalars(
            select(AssemblyRow).where(
                AssemblyRow.community_id == community_id, AssemblyRow.id == assembly_id
            )
        ).one_or_none()
        return None if row is None else _assembly(row)

    def get_shared(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly | None:
        row = self._session.scalars(
            select(AssemblyRow)
            .where(AssemblyRow.community_id == community_id, AssemblyRow.id == assembly_id)
            .with_for_update(read=True, of=AssemblyRow)
        ).one_or_none()
        return None if row is None else _assembly(row)

    def list(
        self, community_id: CommunityId, limit: int, only: Collection[AssemblyId] | None = None
    ) -> Sequence[Assembly]:
        query = select(AssemblyRow).where(AssemblyRow.community_id == community_id)
        if only is not None:
            query = query.where(AssemblyRow.id.in_(only))
        rows = self._session.scalars(
            query.order_by(AssemblyRow.scheduled_at.desc(), AssemblyRow.id).limit(limit)
        )
        return [_assembly(row) for row in rows]


class PostgresAssemblyClosings:
    def __init__(self, session: Session) -> None:
        self._session = session

    def claim(self, community_id: CommunityId, assembly_id: AssemblyId, *, at: datetime) -> bool:
        closed = self._session.scalar(
            update(AssemblyRow)
            .where(
                AssemblyRow.community_id == community_id,
                AssemblyRow.id == assembly_id,
                AssemblyRow.status == AssemblyStatus.OPEN.value,
            )
            .values(status=AssemblyStatus.CLOSED.value, closed_at=at)
            .returning(AssemblyRow.id)
        )
        return closed is not None

    def cancel(self, community_id: CommunityId, assembly_id: AssemblyId) -> bool:
        cancelled = self._session.scalar(
            update(AssemblyRow)
            .where(
                AssemblyRow.community_id == community_id,
                AssemblyRow.id == assembly_id,
                AssemblyRow.status == AssemblyStatus.CONVENED.value,
            )
            .values(status=AssemblyStatus.CANCELLED.value)
            .returning(AssemblyRow.id)
        )
        return cancelled is not None


class PostgresAssemblyOpenings:
    def __init__(self, session: Session) -> None:
        self._session = session

    def claim(
        self,
        community_id: CommunityId,
        assembly_id: AssemblyId,
        *,
        at: datetime,
        rules: dict[str, object],
        units_confirmed: int,
        coefficient_total: Decimal,
        attendance_seed: bytes,
    ) -> bool:
        claimed = self._session.scalar(
            update(AssemblyRow)
            .where(
                AssemblyRow.community_id == community_id,
                AssemblyRow.id == assembly_id,
                AssemblyRow.status == AssemblyStatus.CONVENED.value,
            )
            .values(
                status=AssemblyStatus.OPEN.value,
                opened_at=at,
                rules=rules,
                units_confirmed=units_confirmed,
                coefficient_total=coefficient_total,
                attendance_seed=attendance_seed,
            )
            .returning(AssemblyRow.id)
        )
        return claimed is not None

    def copy_units(
        self, community_id: CommunityId, assembly_id: AssemblyId, units: Sequence[UnitCopy]
    ) -> None:
        self._session.execute(
            insert(AssemblyUnitRow),
            [
                {
                    "community_id": community_id,
                    "assembly_id": assembly_id,
                    "unit_id": unit.unit_id,
                    "coefficient": unit.coefficient,
                    "may_vote": unit.may_vote,
                }
                for unit in units
            ],
        )


def _of_present_units(what: Any, community_id: CommunityId, assembly_id: Any) -> Any:
    """Selects `what` over the copies of the units that registered their attendance."""
    return (
        select(what)
        .select_from(AssemblyUnitRow)
        .join(
            AttendanceRow,
            and_(
                AttendanceRow.community_id == AssemblyUnitRow.community_id,
                AttendanceRow.assembly_id == AssemblyUnitRow.assembly_id,
                AttendanceRow.unit_id == AssemblyUnitRow.unit_id,
            ),
        )
        .where(
            AssemblyUnitRow.community_id == community_id,
            AssemblyUnitRow.assembly_id == assembly_id,
        )
    )


def _unit_copy(row: AssemblyUnitRow) -> UnitCopy:
    return UnitCopy(UnitId(row.unit_id), row.coefficient, row.may_vote)


def _attendance(row: AttendanceRow) -> Attendance:
    return Attendance(
        id=AttendanceId(row.id),
        community_id=CommunityId(row.community_id),
        assembly_id=AssemblyId(row.assembly_id),
        unit_id=UnitId(row.unit_id),
        method=Method(row.method),
        person_id=row.person_id,
        registered_by=row.registered_by,
        arrived_at=row.arrived_at,
        representing_person_id=row.representing_person_id,
    )


class PostgresAttendanceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, attendance: Attendance) -> Attendance | None:
        row = self._session.scalars(
            insert(AttendanceRow)
            .values(
                id=attendance.id,
                community_id=attendance.community_id,
                assembly_id=attendance.assembly_id,
                unit_id=attendance.unit_id,
                method=attendance.method.value,
                person_id=attendance.person_id,
                representing_person_id=attendance.representing_person_id,
                registered_by=attendance.registered_by,
                arrived_at=attendance.arrived_at,
            )
            .on_conflict_do_nothing(index_elements=["community_id", "assembly_id", "unit_id"])
            .returning(AttendanceRow)
        ).one_or_none()
        return None if row is None else _attendance(row)

    def of_unit(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_id: UnitId
    ) -> Attendance | None:
        row = self._session.scalars(
            select(AttendanceRow).where(
                AttendanceRow.community_id == community_id,
                AttendanceRow.assembly_id == assembly_id,
                AttendanceRow.unit_id == unit_id,
            )
        ).one_or_none()
        return None if row is None else _attendance(row)

    def of_units(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, Attendance]:
        rows = self._session.scalars(
            select(AttendanceRow).where(
                AttendanceRow.community_id == community_id,
                AttendanceRow.assembly_id == assembly_id,
                AttendanceRow.unit_id.in_(unit_ids),
            )
        )
        return {UnitId(row.unit_id): _attendance(row) for row in rows}

    def list(self, community_id: CommunityId, assembly_id: AssemblyId) -> Sequence[Attendance]:
        rows = self._session.scalars(
            select(AttendanceRow)
            .where(
                AttendanceRow.community_id == community_id,
                AttendanceRow.assembly_id == assembly_id,
            )
            .order_by(AttendanceRow.arrived_at, AttendanceRow.id)
        )
        return [_attendance(row) for row in rows]

    def present(self, community_id: CommunityId, assembly_id: AssemblyId) -> Sequence[UnitCopy]:
        rows = self._session.scalars(_of_present_units(AssemblyUnitRow, community_id, assembly_id))
        return [_unit_copy(row) for row in rows]


def _proxy(row: ProxyRow) -> Proxy:
    return Proxy(
        id=ProxyId(row.id),
        community_id=CommunityId(row.community_id),
        assembly_id=row.assembly_id,
        unit_id=UnitId(row.unit_id),
        grantor_person=row.grantor_person,
        grantee_person=row.grantee_person,
        status=ProxyStatus(row.status),
        granted_at=row.granted_at,
        granted_by=row.granted_by,
        ended_at=row.ended_at,
        ended_by=row.ended_by,
    )


class PostgresProxyRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, proxy: Proxy) -> bool:
        inserted = self._session.scalar(
            insert(ProxyRow)
            .values(
                id=proxy.id,
                community_id=proxy.community_id,
                assembly_id=proxy.assembly_id,
                unit_id=proxy.unit_id,
                grantor_person=proxy.grantor_person,
                grantee_person=proxy.grantee_person,
                status=proxy.status.value,
                granted_at=proxy.granted_at,
                granted_by=proxy.granted_by,
            )
            .on_conflict_do_nothing(
                index_elements=["community_id", "assembly_id", "unit_id"],
                # A literal: a bound parameter cannot be matched to the partial index once
                # PostgreSQL switches to a generic plan on a reused connection.
                index_where=text(f"status = '{ProxyStatus.GRANTED.value}'"),
            )
            .returning(ProxyRow.id)
        )
        return inserted is not None

    def get(self, community_id: CommunityId, proxy_id: ProxyId) -> Proxy | None:
        row = self._session.scalars(
            select(ProxyRow).where(ProxyRow.community_id == community_id, ProxyRow.id == proxy_id)
        ).one_or_none()
        return None if row is None else _proxy(row)

    def count_granted_to(
        self, community_id: CommunityId, assembly_id: AssemblyId, grantee: UUID
    ) -> int:
        return (
            self._session.scalar(
                select(func.count())
                .select_from(ProxyRow)
                .where(
                    ProxyRow.community_id == community_id,
                    ProxyRow.assembly_id == assembly_id,
                    ProxyRow.grantee_person == grantee,
                    ProxyRow.status == ProxyStatus.GRANTED.value,
                )
            )
            or 0
        )

    def end(
        self,
        community_id: CommunityId,
        proxy_id: ProxyId,
        *,
        status: ProxyStatus,
        at: datetime,
        by: UUID | None,
    ) -> bool:
        ended = self._session.scalar(
            update(ProxyRow)
            .where(
                ProxyRow.community_id == community_id,
                ProxyRow.id == proxy_id,
                ProxyRow.status == ProxyStatus.GRANTED.value,
            )
            .values(status=status.value, ended_at=at, ended_by=by)
            .returning(ProxyRow.id)
        )
        return ended is not None

    def granted_for_unit(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_id: UnitId
    ) -> Proxy | None:
        row = self._session.scalars(
            select(ProxyRow).where(
                ProxyRow.community_id == community_id,
                ProxyRow.assembly_id == assembly_id,
                ProxyRow.unit_id == unit_id,
                ProxyRow.status == ProxyStatus.GRANTED.value,
            )
        ).one_or_none()
        return None if row is None else _proxy(row)

    def list(self, community_id: CommunityId, assembly_id: AssemblyId) -> Sequence[Proxy]:
        return self._of_assembly(community_id, assembly_id, true())

    def list_for(
        self,
        community_id: CommunityId,
        assembly_id: AssemblyId,
        person: UUID,
        owned: Collection[UnitId],
    ) -> Sequence[Proxy]:
        holds = and_(
            ProxyRow.grantee_person == person, ProxyRow.status == ProxyStatus.GRANTED.value
        )
        return self._of_assembly(community_id, assembly_id, or_(ProxyRow.unit_id.in_(owned), holds))

    def _of_assembly(
        self, community_id: CommunityId, assembly_id: AssemblyId, which: ColumnElement[bool]
    ) -> Sequence[Proxy]:
        rows = self._session.scalars(
            select(ProxyRow)
            .where(
                ProxyRow.community_id == community_id, ProxyRow.assembly_id == assembly_id, which
            )
            .order_by(ProxyRow.granted_at, ProxyRow.id)
        )
        return [_proxy(row) for row in rows]

    def granted_to(
        self, community_id: CommunityId, person: UUID, assembly_id: AssemblyId | None = None
    ) -> Sequence[Proxy]:
        query = select(ProxyRow).where(
            ProxyRow.community_id == community_id,
            ProxyRow.grantee_person == person,
            ProxyRow.status == ProxyStatus.GRANTED.value,
        )
        if assembly_id is not None:
            query = query.where(ProxyRow.assembly_id == assembly_id)
        return [_proxy(row) for row in self._session.scalars(query)]

    def void_granted_by(
        self, community_id: CommunityId, person: UUID, unit_id: UnitId, at: datetime
    ) -> int:
        open_assemblies = select(AssemblyRow.id).where(
            AssemblyRow.community_id == community_id,
            AssemblyRow.status.in_([AssemblyStatus.CONVENED.value, AssemblyStatus.OPEN.value]),
        )
        voided = self._session.scalars(
            update(ProxyRow)
            .where(
                ProxyRow.community_id == community_id,
                ProxyRow.grantor_person == person,
                ProxyRow.unit_id == unit_id,
                ProxyRow.status == ProxyStatus.GRANTED.value,
                ProxyRow.assembly_id.in_(open_assemblies),
            )
            .values(status=ProxyStatus.VOID.value, ended_at=at)
            .returning(ProxyRow.id)
        )
        return len(list(voided))


class PostgresProxyCodeRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def code_of(self, community_id: CommunityId, person_id: UUID) -> str | None:
        row = self._one(community_id, ProxyCodeRow.person_id == person_id)
        return None if row is None else row.code

    def person_with(self, community_id: CommunityId, code: str) -> UUID | None:
        row = self._one(community_id, ProxyCodeRow.code == code)
        return None if row is None else row.person_id

    def _one(self, community_id: CommunityId, which: ColumnElement[bool]) -> ProxyCodeRow | None:
        # Read again every time: the row may have changed since this session last saw it.
        return self._session.scalars(
            select(ProxyCodeRow)
            .where(ProxyCodeRow.community_id == community_id, which, *self._serves(community_id))
            .execution_options(populate_existing=True)
        ).one_or_none()

    @staticmethod
    def _serves(community_id: CommunityId) -> tuple[ColumnElement[bool], ...]:
        """Not spent, and no assembly of the community has opened since it was made."""
        opened_since = exists().where(
            AssemblyRow.community_id == community_id,
            AssemblyRow.opened_at > ProxyCodeRow.created_at,
        )
        return ProxyCodeRow.used_at.is_(None), ~opened_since

    def spend(self, community_id: CommunityId, person_id: UUID, code: str, *, at: datetime) -> bool:
        spent = self._session.scalar(
            update(ProxyCodeRow)
            .where(
                ProxyCodeRow.community_id == community_id,
                ProxyCodeRow.person_id == person_id,
                ProxyCodeRow.code == code,
                *self._serves(community_id),
            )
            .values(used_at=at)
            .returning(ProxyCodeRow.person_id)
        )
        return spent is not None

    def save(self, community_id: CommunityId, person_id: UUID, code: str, *, at: datetime) -> bool:
        statement = insert(ProxyCodeRow).values(
            community_id=community_id, person_id=person_id, code=code, created_at=at
        )
        try:
            # A savepoint: the caller draws another code in the same transaction.
            with self._session.begin_nested():
                self._session.execute(
                    statement.on_conflict_do_update(
                        index_elements=["community_id", "person_id"],
                        set_={
                            "code": statement.excluded.code,
                            "created_at": statement.excluded.created_at,
                            "used_at": None,
                        },
                    )
                )
        except IntegrityError as error:
            diagnosis = getattr(error.orig, "diag", None)
            if getattr(diagnosis, "constraint_name", None) == CODE_TAKEN:
                return False
            # PostgreSQL's detail quotes the row, so it must not reach a traceback.
            raise RuntimeError("The proxy code could not be saved") from None
        return True


def _question(row: QuestionRow) -> Question:
    return Question(
        id=QuestionId(row.id),
        community_id=CommunityId(row.community_id),
        assembly_id=row.assembly_id,
        position=row.position,
        text=row.text,
        majority=Majority(row.majority),
        ballot=Ballot(row.ballot),
        status=QuestionStatus(row.status),
        created_at=row.created_at,
        opened_at=row.opened_at,
        closed_at=row.closed_at,
        quorum_coefficient=row.quorum_coefficient,
        result=row.result,
    )


class PostgresQuestionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, question: Question) -> Question:
        # Positions are given out one at a time per assembly: a transaction lock on the
        # assembly's questions, so two simultaneous drafts never read the same maximum.
        self._session.execute(
            select(
                func.pg_advisory_xact_lock(
                    func.hashtextextended(f"assemblies.question:{question.assembly_id}", 0)
                )
            )
        )
        next_position = (
            select(func.coalesce(func.max(QuestionRow.position), 0) + 1)
            .where(
                QuestionRow.community_id == question.community_id,
                QuestionRow.assembly_id == question.assembly_id,
            )
            .scalar_subquery()
        )
        row = self._session.scalars(
            insert(QuestionRow)
            .values(
                id=question.id,
                community_id=question.community_id,
                assembly_id=question.assembly_id,
                position=next_position,
                text=question.text,
                majority=question.majority.value,
                ballot=question.ballot.value,
                status=QuestionStatus.DRAFT.value,
                created_at=question.created_at,
            )
            .returning(QuestionRow)
        ).one()
        return _question(row)

    def get(self, community_id: CommunityId, question_id: QuestionId) -> Question | None:
        row = self._session.scalars(
            select(QuestionRow).where(
                QuestionRow.community_id == community_id, QuestionRow.id == question_id
            )
        ).one_or_none()
        return None if row is None else _question(row)

    def list(self, community_id: CommunityId, assembly_id: AssemblyId) -> Sequence[Question]:
        rows = self._session.scalars(
            select(QuestionRow)
            .where(QuestionRow.community_id == community_id, QuestionRow.assembly_id == assembly_id)
            .order_by(QuestionRow.position)
        )
        return [_question(row) for row in rows]

    @staticmethod
    def _present(community_id: CommunityId, assembly_id: Any) -> Any:
        total = func.coalesce(func.sum(AssemblyUnitRow.coefficient), 0)
        return _of_present_units(total, community_id, assembly_id)

    def present_coefficient(self, community_id: CommunityId, assembly_id: AssemblyId) -> Decimal:
        return Decimal(self._session.scalar(self._present(community_id, assembly_id)) or 0)

    def another_is_open(self, community_id: CommunityId, assembly_id: AssemblyId) -> bool:
        return (
            self._session.scalars(
                select(QuestionRow.id)
                .where(
                    QuestionRow.community_id == community_id,
                    QuestionRow.assembly_id == assembly_id,
                    QuestionRow.status == QuestionStatus.OPEN.value,
                )
                .limit(1)
            ).first()
            is not None
        )

    def open(self, community_id: CommunityId, question_id: QuestionId, *, at: datetime) -> bool:
        # The quorum base is read in the same statement that opens the question, so it is
        # exactly the attendance present at that instant, never a stale earlier read.
        base = self._present(community_id, QuestionRow.assembly_id).scalar_subquery()
        try:
            # A savepoint: the unique violation must not abort the caller's transaction, which
            # still reads the question to say why it lost.
            with self._session.begin_nested():
                opened = self._session.scalar(
                    update(QuestionRow)
                    .where(
                        QuestionRow.community_id == community_id,
                        QuestionRow.id == question_id,
                        QuestionRow.status == QuestionStatus.DRAFT.value,
                    )
                    .values(status=QuestionStatus.OPEN.value, opened_at=at, quorum_coefficient=base)
                    .returning(QuestionRow.id)
                )
        except IntegrityError as error:
            if getattr(error.orig, "sqlstate", None) == UNIQUE_VIOLATION:
                return False  # another question of this assembly opened first
            raise
        return opened is not None

    def close(self, community_id: CommunityId, question_id: QuestionId, *, at: datetime) -> bool:
        closed = self._session.scalar(
            update(QuestionRow)
            .where(
                QuestionRow.community_id == community_id,
                QuestionRow.id == question_id,
                QuestionRow.status == QuestionStatus.OPEN.value,
            )
            .values(status=QuestionStatus.CLOSED.value, closed_at=at)
            .returning(QuestionRow.id)
        )
        return closed is not None

    def save_result(
        self, community_id: CommunityId, question_id: QuestionId, result: dict[str, object]
    ) -> None:
        self._session.execute(
            update(QuestionRow)
            .where(
                QuestionRow.community_id == community_id,
                QuestionRow.id == question_id,
                QuestionRow.status == QuestionStatus.CLOSED.value,
                QuestionRow.result.is_(None),
            )
            .values(result=result)
        )


class PostgresVoteRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def counted(
        self, community_id: CommunityId, question: Question
    ) -> tuple[dict[VoteOption, OptionTotal], int, int]:
        """What the votes add up to per option (weighted by the coefficient copied when the
        assembly opened), how many units participated and how many votes or participations are
        stored; the last two let the caller check that what was counted is what is stored."""
        # Options and the stored count are read in ONE statement, so a vote committing between
        # two reads cannot make them disagree and raise a false alert.
        if question.ballot is Ballot.OPEN:
            stored_votes = (
                select(func.count())
                .select_from(VoteRow)
                .where(VoteRow.community_id == community_id, VoteRow.question_id == question.id)
                .scalar_subquery()
            )
            grouped = self._session.execute(
                select(
                    VoteRow.option,
                    func.count(),
                    func.coalesce(func.sum(AssemblyUnitRow.coefficient), 0),
                    stored_votes,
                )
                .select_from(VoteRow)
                .join(
                    AssemblyUnitRow,
                    and_(
                        AssemblyUnitRow.community_id == VoteRow.community_id,
                        AssemblyUnitRow.assembly_id == question.assembly_id,
                        AssemblyUnitRow.unit_id == VoteRow.unit_id,
                    ),
                )
                .where(VoteRow.community_id == community_id, VoteRow.question_id == question.id)
                .group_by(VoteRow.option)
            ).all()
            counted = {
                VoteOption(option): OptionTotal(int(votes), Decimal(coefficient))
                for option, votes, coefficient, _ in grouped
            }
            stored = int(grouped[0][3]) if grouped else 0
            return counted, stored, stored
        participations = (
            select(func.count())
            .select_from(ParticipationRow)
            .where(
                ParticipationRow.community_id == community_id,
                ParticipationRow.question_id == question.id,
            )
            .scalar_subquery()
        )
        anchor = select(literal(1).label("one")).subquery()
        tally = self._session.execute(
            select(TallyRow.option, TallyRow.votes, TallyRow.coefficient, participations)
            .select_from(anchor)
            .outerjoin(
                TallyRow,
                and_(TallyRow.community_id == community_id, TallyRow.question_id == question.id),
            )
        ).all()
        counted = {
            VoteOption(option): OptionTotal(int(votes), Decimal(coefficient))
            for option, votes, coefficient, _ in tally
            if option is not None
        }
        participated = int(tally[0][3] or 0)
        return counted, participated, participated

    def votes_of(
        self, community_id: CommunityId, question: Question, units: Collection[UnitId] | None
    ) -> list[tuple[UnitId, VoteOption | None]]:
        """The units that voted and, on an open ballot, what each chose; `units` limits it.
        A secret ballot gives the units that voted and never an option."""
        if question.ballot is Ballot.OPEN:
            query = select(VoteRow.unit_id, VoteRow.option).where(
                VoteRow.community_id == community_id, VoteRow.question_id == question.id
            )
            if units is not None:
                query = query.where(VoteRow.unit_id.in_(units))
            return [
                (UnitId(unit), VoteOption(option))
                for unit, option in self._session.execute(query.order_by(VoteRow.unit_id))
            ]
        participations = select(ParticipationRow.unit_id).where(
            ParticipationRow.community_id == community_id,
            ParticipationRow.question_id == question.id,
        )
        if units is not None:
            participations = participations.where(ParticipationRow.unit_id.in_(units))
        return [
            (UnitId(unit), None)
            for unit in self._session.scalars(participations.order_by(ParticipationRow.unit_id))
        ]

    def cast(
        self,
        community_id: CommunityId,
        question: Question,
        unit_id: UnitId,
        representative: UUID,
        option: VoteOption,
    ) -> bool:
        # One insert that reads the question under a share lock: closing is an update of its
        # status, which waits for the votes in flight, and a vote that comes after finds it
        # closed and writes nothing. The unit must have been copied, may vote and be present.
        eligible = (
            select(
                QuestionRow.community_id,
                QuestionRow.id,
                literal(unit_id, Uuid()),
                literal(representative, Uuid()),
            )
            .select_from(QuestionRow)
            .join(
                AssemblyUnitRow,
                and_(
                    AssemblyUnitRow.community_id == QuestionRow.community_id,
                    AssemblyUnitRow.assembly_id == QuestionRow.assembly_id,
                    AssemblyUnitRow.unit_id == unit_id,
                    AssemblyUnitRow.may_vote.is_(True),
                ),
            )
            .join(
                AttendanceRow,
                and_(
                    AttendanceRow.community_id == QuestionRow.community_id,
                    AttendanceRow.assembly_id == QuestionRow.assembly_id,
                    AttendanceRow.unit_id == unit_id,
                ),
            )
            .where(
                QuestionRow.community_id == community_id,
                QuestionRow.id == question.id,
                QuestionRow.status == QuestionStatus.OPEN.value,
            )
            .with_for_update(read=True, of=QuestionRow)
        )
        if question.ballot is Ballot.OPEN:
            written = self._session.scalar(
                insert(VoteRow)
                .from_select(
                    ["community_id", "question_id", "unit_id", "representative_person", "option"],
                    eligible.add_columns(literal(option.value, String())),
                )
                .on_conflict_do_nothing()
                .returning(VoteRow.unit_id)
            )
            return written is not None
        written = self._session.scalar(
            insert(ParticipationRow)
            .from_select(
                ["community_id", "question_id", "unit_id", "representative_person"], eligible
            )
            .on_conflict_do_nothing()
            .returning(ParticipationRow.unit_id)
        )
        if written is None:
            return False
        # Counted in the same transaction, with nothing that names the unit.
        counted = (
            select(
                literal(community_id, Uuid()),
                literal(question.id, Uuid()),
                literal(option.value, String()),
                literal(1, Integer()),
                AssemblyUnitRow.coefficient,
            )
            .where(
                AssemblyUnitRow.community_id == community_id,
                AssemblyUnitRow.assembly_id == question.assembly_id,
                AssemblyUnitRow.unit_id == unit_id,
            )
            .subquery()
        )
        statement = insert(TallyRow).from_select(
            ["community_id", "question_id", "option", "votes", "coefficient"], select(counted)
        )
        self._session.execute(
            statement.on_conflict_do_update(
                index_elements=["community_id", "question_id", "option"],
                set_={
                    "votes": TallyRow.votes + 1,
                    "coefficient": TallyRow.coefficient + statement.excluded.coefficient,
                },
            )
        )
        return True

    def earlier_option(
        self, community_id: CommunityId, question_id: QuestionId, unit_id: UnitId
    ) -> VoteOption | None:
        found = self._session.scalar(
            select(VoteRow.option).where(
                VoteRow.community_id == community_id,
                VoteRow.question_id == question_id,
                VoteRow.unit_id == unit_id,
            )
        )
        return None if found is None else VoteOption(found)

    def has_participated(
        self, community_id: CommunityId, question_id: QuestionId, unit_id: UnitId
    ) -> bool:
        return (
            self._session.scalars(
                select(ParticipationRow.unit_id).where(
                    ParticipationRow.community_id == community_id,
                    ParticipationRow.question_id == question_id,
                    ParticipationRow.unit_id == unit_id,
                )
            ).first()
            is not None
        )

    def standing(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_id: UnitId
    ) -> UnitStanding:
        copied = self._session.scalar(
            select(AssemblyUnitRow.may_vote).where(
                AssemblyUnitRow.community_id == community_id,
                AssemblyUnitRow.assembly_id == assembly_id,
                AssemblyUnitRow.unit_id == unit_id,
            )
        )
        present = (
            self._session.scalars(
                select(AttendanceRow.id).where(
                    AttendanceRow.community_id == community_id,
                    AttendanceRow.assembly_id == assembly_id,
                    AttendanceRow.unit_id == unit_id,
                )
            ).first()
            is not None
        )
        return UnitStanding(copied=copied is not None, may_vote=bool(copied), present=present)


class ResidentsPeople:
    """`residents.api` as the `People` port."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def lock(self, community_id: CommunityId, person_id: UUID) -> bool:
        try:
            return lock_person(self._session, community_id, PersonId(person_id))
        except PersonBusy as error:
            raise HolderBusy from error

    def can_hold_proxy(self, community_id: CommunityId, person_id: UUID, at: datetime) -> bool:
        person = PersonId(person_id)
        return account_of(self._session, community_id, person) is not None and is_resident(
            self._session, community_id, person, at
        )

    def has_unit_access(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> bool:
        return has_unit_access(self._session, community_id, PersonId(person_id), unit_id, at)


class ResidentsOwners:
    """`residents.api` as the `Owners` port, and the unit's lock its changes of owner take."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def lock(self, community_id: CommunityId, unit_id: UnitId) -> bool:
        try:
            return lock_unit(self._session, community_id, unit_id)
        except UnitBusy as error:
            raise UnitInUse from error

    def is_owner(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> bool:
        return is_owner(self._session, community_id, PersonId(person_id), unit_id, at)

    def owner_since(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> datetime | None:
        # A person has one relation at a time with a unit, so an owner's is the one that began.
        person = PersonId(person_id)
        if not is_owner(self._session, community_id, person, unit_id, at):
            return None
        return relation_started(self._session, community_id, person, unit_id, at)

    def unit_has_owner(self, community_id: CommunityId, unit_id: UnitId, at: datetime) -> bool:
        return unit_has_owner(self._session, community_id, unit_id, at)


class CopiedUnits:
    """The units copied when the assembly opened, as the `UnitsOfAssembly` port."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def has(self, community_id: CommunityId, assembly_id: AssemblyId, unit_id: UnitId) -> bool:
        return (
            self._session.scalar(
                select(AssemblyUnitRow.unit_id).where(
                    AssemblyUnitRow.community_id == community_id,
                    AssemblyUnitRow.assembly_id == assembly_id,
                    AssemblyUnitRow.unit_id == unit_id,
                )
            )
            is not None
        )


class PostgresUnitFacts:
    """The copied units, `communities.api` and `residents.api` as the `UnitFacts` and
    `UnitNames` ports."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def labels(
        self, community_id: CommunityId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, tuple[str, str]]:
        return unit_labels(self._session, community_id, unit_ids)

    def community_labels(self, community_id: CommunityId) -> dict[UnitId, tuple[str, str]]:
        return community_unit_labels(self._session, community_id)

    def names(self, community_id: CommunityId, person_ids: Collection[UUID]) -> dict[UUID, str]:
        persons = {PersonId(person) for person in person_ids}
        found = names_of_persons(self._session, community_id, persons)
        return {person: name for person, name in found.items()}

    def current_coefficients(
        self, community_id: CommunityId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, Decimal]:
        return unit_coefficients(self._session, community_id, unit_ids)

    def copied(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, UnitCopy]:
        rows = self._session.scalars(
            select(AssemblyUnitRow).where(
                AssemblyUnitRow.community_id == community_id,
                AssemblyUnitRow.assembly_id == assembly_id,
                AssemblyUnitRow.unit_id.in_(unit_ids),
            )
        )
        return {UnitId(row.unit_id): _unit_copy(row) for row in rows}


class CommunityCensus:
    """`communities.api` and `account_status.api` as the `Census` port."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def coefficients(self, community_id: CommunityId) -> dict[UnitId, Decimal]:
        return community_unit_coefficients(self._session, community_id)

    def in_good_standing(
        self, community_id: CommunityId, unit_ids: Collection[UnitId], at: datetime
    ) -> frozenset[UnitId]:
        return in_good_standing(self._session, community_id, unit_ids, at)


class CommunityRulesInForce:
    """`communities.api` as the `Rules` port."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def __call__(self, community_id: CommunityId) -> CommunityRules:
        return community_rules(self._session, community_id)


class NotificationsNotices:
    """`residents.api.audience` and `notifications.api` as the `Notices` port."""

    def __init__(self, session: Session, clock: Clock) -> None:
        self._session = session
        self._clock = clock

    def audience(self, community_id: CommunityId, at: datetime) -> list[UUID]:
        return list(audience(self._session, community_id, at))

    def send(
        self, community_id: CommunityId, recipients: Sequence[UUID], subject: str, body: str
    ) -> None:
        notify(
            self._session,
            self._clock,
            community_id=community_id,
            recipients=list(recipients),
            subject=subject,
            body=body,
        )


class PostgresMinutesRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, minutes: StoredMinutes) -> bool:
        written = self._session.scalars(
            insert(MinutesRow)
            .values(
                id=minutes.id,
                community_id=minutes.community_id,
                assembly_id=minutes.assembly_id,
                content=minutes.content,
                sha256=minutes.sha256,
                generated_at=minutes.generated_at,
            )
            .on_conflict_do_nothing(index_elements=["community_id", "assembly_id"])
            .returning(MinutesRow.id)
        ).one_or_none()
        return written is not None

    def get(self, community_id: CommunityId, assembly_id: AssemblyId) -> StoredMinutes | None:
        row = self._session.scalars(
            select(MinutesRow).where(
                MinutesRow.community_id == community_id, MinutesRow.assembly_id == assembly_id
            )
        ).one_or_none()
        if row is None:
            return None
        return StoredMinutes(
            id=MinutesId(row.id),
            community_id=CommunityId(row.community_id),
            assembly_id=AssemblyId(row.assembly_id),
            content=row.content,
            sha256=row.sha256,
            generated_at=row.generated_at,
        )

    def exists(self, community_id: CommunityId, assembly_id: AssemblyId) -> bool:
        return (
            self._session.scalar(
                select(MinutesRow.id).where(
                    MinutesRow.community_id == community_id, MinutesRow.assembly_id == assembly_id
                )
            )
            is not None
        )


class SharedMinutesQueue:
    """The job that writes the minutes, queued on the caller's session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def enqueue(self, community_id: CommunityId, assembly_id: AssemblyId, *, now: datetime) -> None:
        enqueue_job(
            self._session,
            community_id=community_id,
            kind=GENERATE_MINUTES,
            payload={"assembly_id": str(assembly_id)},
            now=now,
        )


class PostgresMinutesSources:
    def __init__(self, session: Session) -> None:
        self._session = session

    def coefficients(
        self, community_id: CommunityId, assembly_id: AssemblyId
    ) -> dict[UnitId, Decimal]:
        rows = self._session.execute(
            select(AssemblyUnitRow.unit_id, AssemblyUnitRow.coefficient).where(
                AssemblyUnitRow.community_id == community_id,
                AssemblyUnitRow.assembly_id == assembly_id,
            )
        )
        return {UnitId(row.unit_id): row.coefficient for row in rows}

    def labels(self, community_id: CommunityId, unit_ids: Collection[UnitId]) -> dict[UnitId, str]:
        found = unit_labels(self._session, community_id, unit_ids)
        return {unit: f"{tower} {number}".strip() for unit, (tower, number) in found.items()}

    def community_name(self, community_id: CommunityId) -> str:
        return community_names(self._session, [community_id]).get(community_id, "Conjunto")
