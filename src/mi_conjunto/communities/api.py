"""Public interface of communities: the only thing other modules may import.

- `unit_coefficients`: the coefficient (a percentage, `Decimal`) of each requested unit of
  one community. Unknown ids, and ids of other communities, are absent from the answer.
  A missing entry means "unknown or not visible under the current community context",
  never a coefficient of zero; callers must treat it as an error, not as 0.
  The caller's session should already carry the community context (row-level security).
- `community_rules`: the configurable rules in force for one community (defaults for the
  rules never changed). An event that must not change with later edits copies them when
  it opens (rule 16). The session must carry this community's context; otherwise it
  raises `RuntimeError` rather than answer the defaults.
"""

from collections.abc import Collection
from decimal import Decimal

from sqlalchemy.orm import Session

from mi_conjunto.communities.adapters.postgres_rules_repository import PostgresRulesRepository
from mi_conjunto.communities.adapters.postgres_unit_repository import PostgresUnitRepository
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.rules import CommunityRules, LotteryFrequency
from mi_conjunto.communities.domain.unit import UnitId


def unit_coefficients(
    session: Session, community_id: CommunityId, unit_ids: Collection[UnitId]
) -> dict[UnitId, Decimal]:
    return PostgresUnitRepository(session).coefficients(community_id, unit_ids)


def community_rules(session: Session, community_id: CommunityId) -> CommunityRules:
    return PostgresRulesRepository(session).get(community_id)


__all__ = [
    "CommunityId",
    "CommunityRules",
    "LotteryFrequency",
    "UnitId",
    "community_rules",
    "unit_coefficients",
]
