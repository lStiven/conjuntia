"""CommunityRepository on Postgres."""

from __future__ import annotations

from collections.abc import Collection
from datetime import UTC

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from mi_conjunto.communities.adapters.tables import CommunityRow
from mi_conjunto.communities.application.load_units import LoadInProgress
from mi_conjunto.communities.domain.community import Community, CommunityId
from mi_conjunto.communities.domain.nit import Nit

# How long `lock` waits for a competing transaction (a short load) before giving up.
LOCK_TIMEOUT_MS = 5_000
LOCK_NOT_AVAILABLE = "55P03"


def set_lock_timeout(session: Session, milliseconds: int) -> str:
    """Sets the transaction's `lock_timeout` and returns the one it had, for
    `restore_lock_timeout`."""
    previous = str(session.execute(text("SELECT current_setting('lock_timeout')")).scalar_one())
    session.execute(
        text("SELECT set_config('lock_timeout', :ms, true)"), {"ms": f"{milliseconds}ms"}
    )
    return previous


def restore_lock_timeout(session: Session, previous: str) -> None:
    """Gives the transaction back its own timeout, so a later wait is not cut short by the one
    meant for a single lock. After a failed lock the transaction is aborted anyway."""
    session.execute(
        text("SELECT set_config('lock_timeout', :previous, true)"), {"previous": previous}
    )


class PostgresCommunityRepository:
    """Works inside the caller's session and transaction; it never commits."""

    def __init__(self, session: Session, lock_timeout_ms: int = LOCK_TIMEOUT_MS) -> None:
        self._session = session
        self._lock_timeout_ms = lock_timeout_ms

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
        return self._session.execute(statement).scalar_one_or_none() is not None

    def get(self, community_id: CommunityId) -> Community | None:
        row = self._session.get(CommunityRow, community_id)
        return None if row is None else _to_domain(row)

    def all(self) -> list[Community]:
        # The community table is global (no row-level security), so this sees every row.
        rows = self._session.scalars(
            select(CommunityRow).order_by(CommunityRow.name, CommunityRow.id)
        )
        return [_to_domain(row) for row in rows]

    def ids(self) -> list[CommunityId]:
        return [CommunityId(i) for i in self._session.scalars(select(CommunityRow.id))]

    def names(self, community_ids: Collection[CommunityId]) -> dict[CommunityId, str]:
        rows = self._session.execute(
            select(CommunityRow.id, CommunityRow.name).where(CommunityRow.id.in_(community_ids))
        )
        return {CommunityId(id_): name for id_, name in rows}

    def lock(self, community_id: CommunityId) -> bool:
        # The community table is global (no row-level security), so FOR UPDATE sees every row.
        previous = set_lock_timeout(self._session, self._lock_timeout_ms)
        try:
            found = (
                self._session.execute(
                    select(CommunityRow.id).where(CommunityRow.id == community_id).with_for_update()
                ).scalar_one_or_none()
                is not None
            )
            restore_lock_timeout(self._session, previous)
            return found
        except OperationalError as error:
            if getattr(error.orig, "sqlstate", None) == LOCK_NOT_AVAILABLE:
                raise LoadInProgress(
                    "Another operation on this community's units is in progress"
                ) from error
            raise


def _to_domain(row: CommunityRow) -> Community:
    return Community(
        id=CommunityId(row.id),
        name=row.name,
        nit=Nit.parse(row.nit),
        city=row.city,
        address=row.address,
        created_at=row.created_at.astimezone(UTC),
    )
