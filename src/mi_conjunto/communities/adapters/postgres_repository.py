"""CommunityRepository on Postgres."""

from __future__ import annotations

from datetime import UTC

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from mi_conjunto.communities.adapters.tables import CommunityRow
from mi_conjunto.communities.domain.community import Community, CommunityId
from mi_conjunto.communities.domain.nit import Nit


class PostgresCommunityRepository:
    """Works inside the caller's session and transaction; it never commits."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, community: Community) -> bool:
        statement = (
            insert(CommunityRow)
            .values(
                id=community.id,
                name=community.name,
                nit=str(community.nit),
                city=community.city,
                address=community.address,
                created_at=community.created_at,
            )
            .on_conflict_do_nothing(index_elements=[CommunityRow.nit])
            .returning(CommunityRow.id)
        )
        # No row back means the NIT was taken: Postgres resolved the race, not Python.
        return self._session.execute(statement).scalar_one_or_none() is not None

    def get(self, community_id: CommunityId) -> Community | None:
        row = self._session.get(CommunityRow, community_id)
        return None if row is None else _to_domain(row)


def _to_domain(row: CommunityRow) -> Community:
    return Community(
        id=CommunityId(row.id),
        name=row.name,
        nit=Nit.parse(row.nit),
        city=row.city,
        address=row.address,
        created_at=row.created_at.astimezone(UTC),
    )
