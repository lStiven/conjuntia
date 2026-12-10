"""PostgreSQL and the other modules' `api.py`, as the ports of the assemblies use cases."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from mi_conjunto.account_status.api import in_good_standing
from mi_conjunto.assemblies.adapters.tables import (
    AssemblyRow,
    AssemblyUnitRow,
    AttendanceRow,
    ProxyRow,
)
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId, AssemblyStatus
from mi_conjunto.assemblies.domain.attendance import Attendance, AttendanceId, Method
from mi_conjunto.assemblies.domain.opening import UnitCopy
from mi_conjunto.assemblies.domain.proxy import Proxy, ProxyId, ProxyStatus
from mi_conjunto.communities.api import (
    CommunityId,
    CommunityRules,
    UnitId,
    community_rules,
    community_unit_coefficients,
)
from mi_conjunto.notifications.api import notify
from mi_conjunto.residents.api import (
    PersonId,
    account_of,
    audience,
    is_owner,
    is_resident,
    lock_person,
    unit_has_owner,
)
from mi_conjunto.shared.api import Clock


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

    def list(self, community_id: CommunityId, limit: int) -> Sequence[Assembly]:
        rows = self._session.scalars(
            select(AssemblyRow)
            .where(AssemblyRow.community_id == community_id)
            .order_by(AssemblyRow.scheduled_at.desc(), AssemblyRow.id)
            .limit(limit)
        )
        return [_assembly(row) for row in rows]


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
                index_where=ProxyRow.status == ProxyStatus.GRANTED.value,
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

    def list(
        self, community_id: CommunityId, assembly_id: AssemblyId, person: UUID | None
    ) -> Sequence[Proxy]:
        query = select(ProxyRow).where(
            ProxyRow.community_id == community_id, ProxyRow.assembly_id == assembly_id
        )
        if person is not None:
            query = query.where(
                or_(ProxyRow.grantor_person == person, ProxyRow.grantee_person == person)
            )
        rows = self._session.scalars(query.order_by(ProxyRow.granted_at, ProxyRow.id))
        return [_proxy(row) for row in rows]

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


class ResidentsPeople:
    """`residents.api` as the `People` port."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def lock(self, community_id: CommunityId, person_id: UUID) -> bool:
        return lock_person(self._session, community_id, PersonId(person_id))

    def can_hold_proxy(self, community_id: CommunityId, person_id: UUID, at: datetime) -> bool:
        person = PersonId(person_id)
        return account_of(self._session, community_id, person) is not None and is_resident(
            self._session, community_id, person, at
        )


class ResidentsOwners:
    """`residents.api` as the `Owners` port."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def is_owner(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> bool:
        return is_owner(self._session, community_id, PersonId(person_id), unit_id, at)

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
