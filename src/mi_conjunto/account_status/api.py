"""Public interface of account_status: the only thing other modules may import.

- `in_good_standing(session, community_id, unit_ids, at)`: the units of `unit_ids` that exist
  in the community and had no outstanding item recorded at the instant `at` (a naive `at` raises
  `ValueError`). Callers pass the units they know at `at` (the lottery's own list, the
  assembly's census); existence is not checked at `at`, only now, and units are never deleted.
  The instant is always given by the caller (the cutoff of a lottery, the deadline of an
  assembly); nothing here reads the system clock. An unknown unit, or one of another
  community, is never in the answer: callers must treat absence as "not in good standing".
  The session should already carry the community context (row-level security).
"""

from collections.abc import Collection
from datetime import datetime

from sqlalchemy.orm import Session

from mi_conjunto.account_status.adapters.postgres_repositories import ManualAccountStatus
from mi_conjunto.communities.api import CommunityId, UnitId


def in_good_standing(
    session: Session, community_id: CommunityId, unit_ids: Collection[UnitId], at: datetime
) -> frozenset[UnitId]:
    if at.tzinfo is None:
        raise ValueError("`at` must be timezone-aware: instants are UTC")
    return ManualAccountStatus(session).in_good_standing(community_id, unit_ids, at)


__all__ = ["in_good_standing"]
