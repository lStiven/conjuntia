"""PostgreSQL and the other modules' `api.py`, as the ports of the assemblies use cases."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from mi_conjunto.account_status.api import in_good_standing
from mi_conjunto.assemblies.adapters.tables import AssemblyRow, AssemblyUnitRow
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId, AssemblyStatus
from mi_conjunto.assemblies.domain.opening import UnitCopy
from mi_conjunto.communities.api import (
    CommunityId,
    CommunityRules,
    UnitId,
    community_rules,
    community_unit_coefficients,
)
from mi_conjunto.notifications.api import notify
from mi_conjunto.residents.api import audience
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
