"""Postgres adapters of gatehouse.

Row-level security is the first isolation layer; every query also filters by community. They
work inside the caller's session and transaction and never commit.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from mi_conjunto.communities.api import (
    CommunityId,
    UnitId,
    community_rules,
    lock_unit,
    unit_labels,
)
from mi_conjunto.gatehouse.adapters.tables import (
    GateEventRow,
    GateRow,
    PackageRow,
    QrEntryRow,
    ShortCodeFailureRow,
    TemporaryPassRow,
    VisitorRow,
    VisitQrRow,
)
from mi_conjunto.gatehouse.application.gate_log import SHIP_GATE_EVENT
from mi_conjunto.gatehouse.domain.gate_log import EventKind, GateEvent, GateEventId, Via
from mi_conjunto.gatehouse.domain.short_code import RecentFailures
from mi_conjunto.gatehouse.domain.visit import (
    Gate,
    GateId,
    Package,
    PackageId,
    PassId,
    PassView,
    QrId,
    QrStatus,
    QrView,
    TemporaryPass,
    VisitorId,
    VisitQr,
)
from mi_conjunto.notifications.api import notify
from mi_conjunto.residents.api import PersonId, has_unit_access, is_titular, titulars_of_unit
from mi_conjunto.shared.api import Clock, enqueue_job


def _gate(row: GateRow) -> Gate:
    return Gate(GateId(row.id), CommunityId(row.community_id), row.name)


class PostgresGateRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, gate: Gate) -> bool:
        inserted = self._session.execute(
            insert(GateRow)
            .values(id=gate.id, community_id=gate.community_id, name=gate.name)
            .on_conflict_do_nothing(constraint="uq_gate_community_name")
            .returning(GateRow.id)
        ).scalar_one_or_none()
        return inserted is not None

    def get(self, community_id: CommunityId, gate_id: GateId) -> Gate | None:
        row = self._session.scalars(
            select(GateRow).where(GateRow.community_id == community_id, GateRow.id == gate_id)
        ).one_or_none()
        return None if row is None else _gate(row)

    def list(self, community_id: CommunityId) -> Sequence[Gate]:
        rows = self._session.scalars(
            select(GateRow).where(GateRow.community_id == community_id).order_by(GateRow.name)
        )
        return [_gate(row) for row in rows]


def _qr(row: VisitQrRow) -> VisitQr:
    return VisitQr(
        id=QrId(row.id),
        community_id=CommunityId(row.community_id),
        unit_id=UnitId(row.unit_id),
        visitor_id=VisitorId(row.visitor_id),
        issued_by=row.issued_by,
        valid_on=row.valid_on,
        status=QrStatus(row.status),
        issued_at=row.issued_at,
        voided_at=row.voided_at,
        void_reason=row.void_reason,
    )


class PostgresQrRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, qr: VisitQr, visitor_name: str, issued_ip: str | None) -> None:
        self._session.add(
            VisitorRow(id=qr.visitor_id, community_id=qr.community_id, name=visitor_name)
        )
        self._session.flush()  # the visitor first: the code's foreign key points to it
        self._session.add(
            VisitQrRow(
                id=qr.id,
                community_id=qr.community_id,
                unit_id=qr.unit_id,
                visitor_id=qr.visitor_id,
                issued_by=qr.issued_by,
                valid_on=qr.valid_on,
                status=qr.status.value,
                issued_at=qr.issued_at,
                issued_ip=issued_ip,
            )
        )
        self._session.flush()

    def _views(self, community_id: CommunityId, *conditions: ColumnElement[bool]) -> list[QrView]:
        rows = self._session.execute(
            select(VisitQrRow, VisitorRow.name, QrEntryRow.entered_at)
            .join(
                VisitorRow,
                (VisitorRow.community_id == VisitQrRow.community_id)
                & (VisitorRow.id == VisitQrRow.visitor_id),
            )
            .outerjoin(
                QrEntryRow,
                (QrEntryRow.community_id == VisitQrRow.community_id)
                & (QrEntryRow.qr_id == VisitQrRow.id),
            )
            .where(VisitQrRow.community_id == community_id, *conditions)
            .order_by(VisitQrRow.valid_on.desc(), VisitQrRow.issued_at.desc())
        )
        return [QrView(_qr(row), name, entered_at) for row, name, entered_at in rows]

    def get(self, community_id: CommunityId, qr_id: QrId) -> QrView | None:
        views = self._views(community_id, VisitQrRow.id == qr_id)
        return views[0] if views else None

    def list_for_unit(self, community_id: CommunityId, unit_id: UnitId) -> Sequence[QrView]:
        return self._views(community_id, VisitQrRow.unit_id == unit_id)

    def ids_of_unit(self, community_id: CommunityId, unit_id: UnitId) -> Sequence[QrId]:
        ids = self._session.scalars(
            select(VisitQrRow.id).where(
                VisitQrRow.community_id == community_id, VisitQrRow.unit_id == unit_id
            )
        )
        return [QrId(found) for found in ids]

    def count_active(self, community_id: CommunityId, unit_id: UnitId, today: date) -> int:
        return (
            self._session.scalar(
                select(func.count())
                .select_from(VisitQrRow)
                .where(
                    VisitQrRow.community_id == community_id,
                    VisitQrRow.unit_id == unit_id,
                    VisitQrRow.status == QrStatus.ACTIVE.value,
                    VisitQrRow.valid_on >= today,
                )
            )
            or 0
        )

    def count_issued_by(self, community_id: CommunityId, person_id: UUID, since: datetime) -> int:
        return (
            self._session.scalar(
                select(func.count())
                .select_from(VisitQrRow)
                .where(
                    VisitQrRow.community_id == community_id,
                    VisitQrRow.issued_by == person_id,
                    VisitQrRow.issued_at >= since,
                )
            )
            or 0
        )

    def count_issued_from(self, community_id: CommunityId, issued_ip: str, since: datetime) -> int:
        return (
            self._session.scalar(
                select(func.count())
                .select_from(VisitQrRow)
                .where(
                    VisitQrRow.community_id == community_id,
                    VisitQrRow.issued_ip == issued_ip,
                    VisitQrRow.issued_at >= since,
                )
            )
            or 0
        )

    def void(self, community_id: CommunityId, qr_id: QrId, at: datetime, reason: str) -> bool:
        # One conditional statement: of two voids at once, one matches the active row.
        voided = self._session.execute(
            update(VisitQrRow)
            .where(
                VisitQrRow.community_id == community_id,
                VisitQrRow.id == qr_id,
                VisitQrRow.status == QrStatus.ACTIVE.value,
            )
            .values(status=QrStatus.VOID.value, voided_at=at, void_reason=reason)
            .returning(VisitQrRow.id)
        ).scalar_one_or_none()
        return voided is not None

    def void_issued_by(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime, reason: str
    ) -> int:
        return self._void_where(
            community_id,
            at,
            reason,
            VisitQrRow.issued_by == person_id,
            VisitQrRow.unit_id == unit_id,
        )

    def void_of_visitor(
        self, community_id: CommunityId, visitor_id: VisitorId, at: datetime, reason: str
    ) -> int:
        return self._void_where(community_id, at, reason, VisitQrRow.visitor_id == visitor_id)

    def _void_where(
        self,
        community_id: CommunityId,
        at: datetime,
        reason: str,
        *conditions: ColumnElement[bool],
    ) -> int:
        voided = self._session.execute(
            update(VisitQrRow)
            .where(
                VisitQrRow.community_id == community_id,
                VisitQrRow.status == QrStatus.ACTIVE.value,
                *conditions,
            )
            .values(status=QrStatus.VOID.value, voided_at=at, void_reason=reason)
            .returning(VisitQrRow.id)
        )
        return len(voided.all())

    def claim_entry(
        self, community_id: CommunityId, qr_id: QrId, gate_id: GateId, at: datetime
    ) -> bool:
        # The row lock (`FOR SHARE`) orders a void racing this scan; the unique constraint
        # with ON CONFLICT DO NOTHING gives two simultaneous scans exactly one winner.
        claimed = self._session.execute(
            text(
                """
                INSERT INTO gatehouse.qr_entry (id, community_id, qr_id, gate_id, entered_at)
                SELECT :id, community_id, id, :gate_id, :at
                FROM gatehouse.visit_qr
                WHERE community_id = :community_id AND id = :qr_id AND status = 'active'
                FOR SHARE
                ON CONFLICT ON CONSTRAINT uq_qr_entry_community_qr DO NOTHING
                RETURNING qr_id
                """
            ),
            {
                "id": uuid4(),
                "community_id": community_id,
                "qr_id": qr_id,
                "gate_id": gate_id,
                "at": at,
            },
        ).first()
        return claimed is not None

    def has_entered(self, community_id: CommunityId, qr_id: QrId) -> bool:
        return (
            self._session.scalar(
                select(func.count())
                .select_from(QrEntryRow)
                .where(QrEntryRow.community_id == community_id, QrEntryRow.qr_id == qr_id)
            )
            or 0
        ) > 0

    def take_document(
        self, community_id: CommunityId, visitor_id: VisitorId, document: str, document_hmac: str
    ) -> None:
        self._session.execute(
            update(VisitorRow)
            .where(
                VisitorRow.community_id == community_id,
                VisitorRow.id == visitor_id,
                VisitorRow.erased_at.is_(None),
                # The first document typed stays: a pass admits many entries, and a later
                # scan with another document must not replace it.
                VisitorRow.document.is_(None),
            )
            .values(document=document, document_hmac=document_hmac)
        )

    def document_hmac_of(self, community_id: CommunityId, visitor_id: VisitorId) -> str | None:
        return self._session.scalar(
            select(VisitorRow.document_hmac).where(
                VisitorRow.community_id == community_id, VisitorRow.id == visitor_id
            )
        )


def _pass(row: TemporaryPassRow) -> TemporaryPass:
    return TemporaryPass(
        id=PassId(row.id),
        community_id=CommunityId(row.community_id),
        unit_id=UnitId(row.unit_id),
        visitor_id=VisitorId(row.visitor_id),
        issued_by=row.issued_by,
        valid_from=row.valid_from,
        valid_until=row.valid_until,
        days=row.days,
        status=QrStatus(row.status),
        issued_at=row.issued_at,
        voided_at=row.voided_at,
        void_reason=row.void_reason,
    )


class PostgresPassRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, issued: TemporaryPass, visitor_name: str, issued_ip: str | None) -> None:
        self._session.add(
            VisitorRow(id=issued.visitor_id, community_id=issued.community_id, name=visitor_name)
        )
        self._session.flush()  # the visitor first: the pass's foreign key points to it
        self._session.add(
            TemporaryPassRow(
                id=issued.id,
                community_id=issued.community_id,
                unit_id=issued.unit_id,
                visitor_id=issued.visitor_id,
                issued_by=issued.issued_by,
                valid_from=issued.valid_from,
                valid_until=issued.valid_until,
                days=issued.days,
                status=issued.status.value,
                issued_at=issued.issued_at,
                issued_ip=issued_ip,
            )
        )
        self._session.flush()

    def _views(self, community_id: CommunityId, *conditions: ColumnElement[bool]) -> list[PassView]:
        rows = self._session.execute(
            select(TemporaryPassRow, VisitorRow.name)
            .join(
                VisitorRow,
                (VisitorRow.community_id == TemporaryPassRow.community_id)
                & (VisitorRow.id == TemporaryPassRow.visitor_id),
            )
            .where(TemporaryPassRow.community_id == community_id, *conditions)
            .order_by(TemporaryPassRow.valid_from.desc(), TemporaryPassRow.issued_at.desc())
        )
        return [PassView(_pass(row), name) for row, name in rows]

    def get(self, community_id: CommunityId, pass_id: PassId) -> PassView | None:
        views = self._views(community_id, TemporaryPassRow.id == pass_id)
        return views[0] if views else None

    def list_for_unit(self, community_id: CommunityId, unit_id: UnitId) -> Sequence[PassView]:
        return self._views(community_id, TemporaryPassRow.unit_id == unit_id)

    def ids_of_unit(self, community_id: CommunityId, unit_id: UnitId) -> Sequence[PassId]:
        ids = self._session.scalars(
            select(TemporaryPassRow.id).where(
                TemporaryPassRow.community_id == community_id, TemporaryPassRow.unit_id == unit_id
            )
        )
        return [PassId(found) for found in ids]

    def _count(self, community_id: CommunityId, *conditions: ColumnElement[bool]) -> int:
        return (
            self._session.scalar(
                select(func.count())
                .select_from(TemporaryPassRow)
                .where(TemporaryPassRow.community_id == community_id, *conditions)
            )
            or 0
        )

    def count_active(self, community_id: CommunityId, unit_id: UnitId, now: datetime) -> int:
        return self._count(
            community_id,
            TemporaryPassRow.unit_id == unit_id,
            TemporaryPassRow.status == QrStatus.ACTIVE.value,
            TemporaryPassRow.valid_until > now,
        )

    def count_issued_by(self, community_id: CommunityId, person_id: UUID, since: datetime) -> int:
        return self._count(
            community_id,
            TemporaryPassRow.issued_by == person_id,
            TemporaryPassRow.issued_at >= since,
        )

    def count_issued_from(self, community_id: CommunityId, issued_ip: str, since: datetime) -> int:
        return self._count(
            community_id,
            TemporaryPassRow.issued_ip == issued_ip,
            TemporaryPassRow.issued_at >= since,
        )

    def void(self, community_id: CommunityId, pass_id: PassId, at: datetime, reason: str) -> bool:
        voided = self._session.execute(
            update(TemporaryPassRow)
            .where(
                TemporaryPassRow.community_id == community_id,
                TemporaryPassRow.id == pass_id,
                TemporaryPassRow.status == QrStatus.ACTIVE.value,
            )
            .values(status=QrStatus.VOID.value, voided_at=at, void_reason=reason)
            .returning(TemporaryPassRow.id)
        ).scalar_one_or_none()
        return voided is not None

    def hold_active(self, community_id: CommunityId, pass_id: PassId) -> bool:
        held = self._session.execute(
            select(TemporaryPassRow.id)
            .where(
                TemporaryPassRow.community_id == community_id,
                TemporaryPassRow.id == pass_id,
                TemporaryPassRow.status == QrStatus.ACTIVE.value,
            )
            .with_for_update(read=True)
        ).first()
        return held is not None

    def void_issued_by(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime, reason: str
    ) -> int:
        return self._void_where(
            community_id,
            at,
            reason,
            TemporaryPassRow.issued_by == person_id,
            TemporaryPassRow.unit_id == unit_id,
        )

    def void_of_visitor(
        self, community_id: CommunityId, visitor_id: VisitorId, at: datetime, reason: str
    ) -> int:
        return self._void_where(community_id, at, reason, TemporaryPassRow.visitor_id == visitor_id)

    def _void_where(
        self,
        community_id: CommunityId,
        at: datetime,
        reason: str,
        *conditions: ColumnElement[bool],
    ) -> int:
        voided = self._session.execute(
            update(TemporaryPassRow)
            .where(
                TemporaryPassRow.community_id == community_id,
                TemporaryPassRow.status == QrStatus.ACTIVE.value,
                *conditions,
            )
            .values(status=QrStatus.VOID.value, voided_at=at, void_reason=reason)
            .returning(TemporaryPassRow.id)
        )
        return len(voided.all())

    def take_document(
        self, community_id: CommunityId, visitor_id: VisitorId, document: str, document_hmac: str
    ) -> None:
        PostgresQrRepository(self._session).take_document(
            community_id, visitor_id, document, document_hmac
        )

    def document_hmac_of(self, community_id: CommunityId, visitor_id: VisitorId) -> str | None:
        return PostgresQrRepository(self._session).document_hmac_of(community_id, visitor_id)


class PostgresShortCodeFailures:
    def __init__(self, session: Session) -> None:
        self._session = session

    def take_turn(self, community_id: CommunityId, unit_id: UnitId, account_id: UUID) -> None:
        # The account's lock always first, so two attempts never wait for each other.
        for who in (f"account:{account_id}", f"unit:{unit_id}"):
            key = f"gatehouse.short_code:{community_id}:{who}"
            self._session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))

    def recent(
        self, community_id: CommunityId, unit_id: UnitId, account_id: UUID, since: datetime
    ) -> RecentFailures:
        at_unit = ShortCodeFailureRow.unit_id == unit_id
        by_account = ShortCodeFailureRow.account_id == account_id
        unit_count, account_count = self._session.execute(
            select(func.count().filter(at_unit), func.count().filter(by_account)).where(
                ShortCodeFailureRow.community_id == community_id,
                ShortCodeFailureRow.failed_at >= since,
                at_unit | by_account,
            )
        ).one()
        return RecentFailures(by_unit=unit_count, by_account=account_count)

    def record(
        self, community_id: CommunityId, unit_id: UnitId, account_id: UUID, at: datetime
    ) -> None:
        self._session.add(
            ShortCodeFailureRow(
                id=uuid4(),
                community_id=community_id,
                unit_id=unit_id,
                account_id=account_id,
                failed_at=at,
            )
        )
        self._session.flush()


class PostgresVisitorRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(
        self,
        community_id: CommunityId,
        visitor_id: VisitorId,
        name: str,
        document: str,
        document_hmac: str,
    ) -> None:
        self._session.add(
            VisitorRow(
                id=visitor_id,
                community_id=community_id,
                name=name,
                document=document,
                document_hmac=document_hmac,
            )
        )
        self._session.flush()

    def erase(
        self, community_id: CommunityId, visitor_id: VisitorId, at: datetime
    ) -> datetime | None:
        # One conditional statement: a repeat finds nothing to change and reads the first instant.
        self._session.execute(
            update(VisitorRow)
            .where(
                VisitorRow.community_id == community_id,
                VisitorRow.id == visitor_id,
                VisitorRow.erased_at.is_(None),
            )
            .values(name=None, document=None, document_hmac=None, erased_at=at)
        )
        return self._session.scalar(
            select(VisitorRow.erased_at).where(
                VisitorRow.community_id == community_id, VisitorRow.id == visitor_id
            )
        )


class PostgresGateEventRepository:
    """The pending gate log: the event and its shipping job are written together, so a rolled
    back entry leaves neither."""

    def __init__(self, session: Session, clock: Clock) -> None:
        self._session = session
        self._clock = clock

    def add(self, event: GateEvent) -> None:
        self._session.add(
            GateEventRow(
                id=event.id,
                community_id=event.community_id,
                gate_id=event.gate_id,
                kind=event.kind.value,
                via=event.via.value,
                unit_id=event.unit_id,
                visitor_ref=event.visitor_ref,
                document_hmac=event.document_hmac,
                authorised_by=event.authorised_by,
                occurred_at=event.occurred_at,
            )
        )
        self._session.flush()
        enqueue_job(
            self._session,
            community_id=event.community_id,
            kind=SHIP_GATE_EVENT,
            payload={"event_id": str(event.id)},
            now=self._clock.now(),
        )

    def get(self, community_id: CommunityId, event_id: GateEventId) -> GateEvent | None:
        row = self._session.scalars(
            select(GateEventRow).where(
                GateEventRow.community_id == community_id, GateEventRow.id == event_id
            )
        ).one_or_none()
        if row is None:
            return None
        return GateEvent(
            id=GateEventId(row.id),
            community_id=CommunityId(row.community_id),
            gate_id=GateId(row.gate_id),
            kind=EventKind(row.kind),
            via=Via(row.via),
            unit_id=UnitId(row.unit_id),
            occurred_at=row.occurred_at,
            visitor_ref=row.visitor_ref,
            document_hmac=row.document_hmac,
            authorised_by=row.authorised_by,
            delivered_at=row.delivered_at,
        )

    def mark_delivered(
        self, community_id: CommunityId, event_id: GateEventId, at: datetime
    ) -> bool:
        marked = self._session.execute(
            update(GateEventRow)
            .where(
                GateEventRow.community_id == community_id,
                GateEventRow.id == event_id,
                GateEventRow.delivered_at.is_(None),
            )
            # Delivered: the document's HMAC stays only in DynamoDB, with its own one-year TTL.
            .values(delivered_at=at, document_hmac=None)
            .returning(GateEventRow.id)
        ).scalar_one_or_none()
        return marked is not None

    def authorised_visitor(
        self, community_id: CommunityId, unit_id: UnitId, document_hmac: str
    ) -> tuple[VisitorId, UUID] | None:
        """The visitor with that document most recently let in by intercom to the unit, and
        who authorised it, if any (found through the visitor's own HMAC: the event's copy is
        cleared once delivered)."""
        found = self._session.execute(
            select(GateEventRow.visitor_ref, GateEventRow.authorised_by)
            .join(
                VisitorRow,
                (VisitorRow.community_id == GateEventRow.community_id)
                & (VisitorRow.id == GateEventRow.visitor_ref),
            )
            .where(
                GateEventRow.community_id == community_id,
                GateEventRow.unit_id == unit_id,
                GateEventRow.via == Via.AUTHORIZED.value,
                GateEventRow.kind == EventKind.ENTRY.value,
                VisitorRow.document_hmac == document_hmac,
            )
            .order_by(GateEventRow.occurred_at.desc())
            .limit(1)
        ).first()
        if found is None or found.visitor_ref is None or found.authorised_by is None:
            return None
        return VisitorId(found.visitor_ref), found.authorised_by

    def requeue_stale(self, community_id: CommunityId, before: datetime, limit: int) -> int:
        """Queues the shipping job again for events still pending since before `before`, whose
        first jobs are long over. The job is idempotent, so a duplicate is harmless."""
        ids = self._session.scalars(
            select(GateEventRow.id)
            .where(
                GateEventRow.community_id == community_id,
                GateEventRow.delivered_at.is_(None),
                GateEventRow.occurred_at < before,
            )
            .order_by(GateEventRow.occurred_at)
            .limit(limit)
        ).all()
        now = self._clock.now()
        for event_id in ids:
            enqueue_job(
                self._session,
                community_id=community_id,
                kind=SHIP_GATE_EVENT,
                payload={"event_id": str(event_id)},
                now=now,
            )
        return len(ids)


def _package(row: PackageRow) -> Package:
    return Package(
        id=PackageId(row.id),
        community_id=CommunityId(row.community_id),
        unit_id=UnitId(row.unit_id),
        gate_id=GateId(row.gate_id),
        description=row.description,
        received_by=row.received_by,
        received_at=row.received_at,
        delivered_at=row.delivered_at,
        delivered_to=row.delivered_to,
        delivered_by=row.delivered_by,
    )


class PostgresPackageRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, package: Package) -> None:
        self._session.add(
            PackageRow(
                id=package.id,
                community_id=package.community_id,
                unit_id=package.unit_id,
                gate_id=package.gate_id,
                description=package.description,
                received_by=package.received_by,
                received_at=package.received_at,
            )
        )
        self._session.flush()

    def get(self, community_id: CommunityId, package_id: PackageId) -> Package | None:
        row = self._session.scalars(
            select(PackageRow).where(
                PackageRow.community_id == community_id, PackageRow.id == package_id
            )
        ).one_or_none()
        return None if row is None else _package(row)

    def list_for_unit(
        self, community_id: CommunityId, unit_id: UnitId, limit: int, since: datetime | None = None
    ) -> Sequence[Package]:
        conditions = [PackageRow.community_id == community_id, PackageRow.unit_id == unit_id]
        if since is not None:
            conditions.append(PackageRow.received_at >= since)
        rows = self._session.scalars(
            select(PackageRow)
            .where(*conditions)
            .order_by(PackageRow.received_at.desc(), PackageRow.id)
            .limit(limit)
        )
        return [_package(row) for row in rows]

    def list_pending(self, community_id: CommunityId, limit: int) -> Sequence[Package]:
        rows = self._session.scalars(
            select(PackageRow)
            .where(PackageRow.community_id == community_id, PackageRow.delivered_at.is_(None))
            .order_by(PackageRow.received_at, PackageRow.id)
            .limit(limit)
        )
        return [_package(row) for row in rows]

    def deliver(
        self,
        community_id: CommunityId,
        package_id: PackageId,
        person_id: UUID,
        by: UUID,
        at: datetime,
    ) -> bool:
        # One conditional statement: of two deliveries at once, one matches the open row.
        delivered = self._session.execute(
            update(PackageRow)
            .where(
                PackageRow.community_id == community_id,
                PackageRow.id == package_id,
                PackageRow.delivered_at.is_(None),
            )
            .values(delivered_at=at, delivered_to=person_id, delivered_by=by)
            .returning(PackageRow.id)
        ).scalar_one_or_none()
        return delivered is not None


class NotificationsNotices:
    """`notifications.api` as the gatehouse `Notices` port: the email goes through the queue."""

    def __init__(self, session: Session, clock: Clock) -> None:
        self._session = session
        self._clock = clock

    def package_arrived(
        self, community_id: CommunityId, unit_id: UnitId, description: str, at: datetime
    ) -> None:
        recipients = titulars_of_unit(self._session, community_id, unit_id, at)
        if not recipients:
            return
        notify(
            self._session,
            self._clock,
            community_id=community_id,
            recipients=list(recipients),
            subject="Llegó un paquete para tu unidad",
            body=(
                "En la portería hay un paquete para tu unidad: "
                f"{description}.\n\nPuedes pasar a recogerlo."
            ),
        )


class CommunityUnits:
    """`communities.api` as the gatehouse `Units` port."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def lock(self, community_id: CommunityId, unit_id: UnitId) -> bool:
        return lock_unit(self._session, community_id, unit_id)

    def caps(self, community_id: CommunityId) -> tuple[int, int]:
        rules = community_rules(self._session, community_id)
        return rules.max_active_visitor_qr_per_unit, rules.max_active_passes_per_unit

    def pass_days(self, community_id: CommunityId) -> int:
        return community_rules(self._session, community_id).temporary_pass_days

    def label(self, community_id: CommunityId, unit_id: UnitId) -> tuple[str, str]:
        return unit_labels(self._session, community_id, [unit_id]).get(unit_id, ("", ""))


class ResidentsAccess:
    """`residents.api` as the gatehouse `Residency` port."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def is_titular(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> bool:
        return is_titular(self._session, community_id, PersonId(person_id), unit_id, at)

    def has_access(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> bool:
        return has_unit_access(self._session, community_id, PersonId(person_id), unit_id, at)
