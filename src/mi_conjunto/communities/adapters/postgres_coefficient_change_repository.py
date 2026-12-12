"""CoefficientChangeRepository on Postgres: append-only audit of coefficient changes."""

from __future__ import annotations

from datetime import UTC

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from mi_conjunto.communities.adapters.tables import CoefficientChangeRow
from mi_conjunto.communities.domain.coefficient_change import (
    CoefficientChange,
    CoefficientChangeId,
)
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.unit import UnitId


class PostgresCoefficientChangeRepository:
    """Works inside the caller's session and transaction; it never commits. It offers no
    update or delete: the audit is never changed."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, change: CoefficientChange) -> None:
        self._session.execute(
            insert(CoefficientChangeRow).values(
                id=change.id,
                community_id=change.community_id,
                unit_id=change.unit_id,
                previous_coefficient=change.previous,
                new_coefficient=change.new,
                changed_by=change.changed_by,
                by_platform=change.by_platform,
                changed_at=change.changed_at,
            )
        )

    def for_unit(self, community_id: CommunityId, unit_id: UnitId) -> list[CoefficientChange]:
        """The unit's changes, newest first."""
        rows = self._session.scalars(
            select(CoefficientChangeRow)
            .where(
                CoefficientChangeRow.community_id == community_id,
                CoefficientChangeRow.unit_id == unit_id,
            )
            .order_by(CoefficientChangeRow.changed_at.desc(), CoefficientChangeRow.id)
        )
        return [
            CoefficientChange(
                id=CoefficientChangeId(row.id),
                community_id=CommunityId(row.community_id),
                unit_id=UnitId(row.unit_id),
                previous=row.previous_coefficient,
                new=row.new_coefficient,
                changed_by=row.changed_by,
                changed_at=row.changed_at.astimezone(UTC),
                by_platform=row.by_platform,
            )
            for row in rows
        ]
