"""CoefficientChangeRepository on Postgres: append-only audit of coefficient changes."""

from __future__ import annotations

from sqlalchemy import insert
from sqlalchemy.orm import Session

from mi_conjunto.communities.adapters.tables import CoefficientChangeRow
from mi_conjunto.communities.domain.coefficient_change import CoefficientChange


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
