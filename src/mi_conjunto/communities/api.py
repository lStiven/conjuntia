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
- `lock_unit`: locks one unit's row (`FOR NO KEY UPDATE`) until the transaction ends, so
  rules that count rows per unit (`residents`: owners, household, tenants) decide one
  request at a time. `False` when the unit is not visible in that community. Raises
  `UnitBusy` after 5 seconds of waiting.
- `community_exists`: whether the community exists (the table is global).
- `community_ids`: every community's id. The table is global, so a caller outside any
  community (`residents`, linking a person when an invitation is activated) can walk them
  and set each one's context in turn.
- `community_unit_coefficients`: every unit of the community with its coefficient (M11.2: an
  assembly copies them when it opens). The session must carry the community context.
- `unit_ids_by_key`: the unit of each `(tower, number)` asked for (a tower may be empty), keyed
  as asked; surrounding and repeated spaces are ignored, as people type them in a file. Keys
  with no unit in that community are absent.
- `unit_labels`: the `(tower, number)` of each unit asked for; unknown ids are absent.
- `community_unit_labels`: the `(tower, number)` of every unit of the community, by tower and
  number, for the gate staff's picker. The session must carry the community context.
- `check_notice_period(now, event_at, rules)`: raises `NoticeTooShort` when an event is closer
  than the community's minimum days of notice; shared by assemblies and lottery.
- `earliest_event_at(now, rules)`: the first instant `check_notice_period` accepts.
- `community_names`: the name of each community asked for, for a picker of communities.
- `unit_coefficient_changes`: a unit's audited coefficient changes, newest first (who, when,
  before and after). The session must carry the community context.
"""

from collections.abc import Collection
from decimal import Decimal

from sqlalchemy.orm import Session

from mi_conjunto.communities.adapters.postgres_coefficient_change_repository import (
    PostgresCoefficientChangeRepository,
)
from mi_conjunto.communities.adapters.postgres_repository import PostgresCommunityRepository
from mi_conjunto.communities.adapters.postgres_rules_repository import PostgresRulesRepository
from mi_conjunto.communities.adapters.postgres_unit_repository import PostgresUnitRepository
from mi_conjunto.communities.domain.coefficient_change import CoefficientChange
from mi_conjunto.communities.domain.community import CommunityId, normalize_text
from mi_conjunto.communities.domain.rules import (
    CommunityRules,
    LotteryFrequency,
    NoticeTooShort,
    check_notice_period,
    earliest_event_at,
)
from mi_conjunto.communities.domain.unit import UnitBusy, UnitId


def unit_coefficients(
    session: Session, community_id: CommunityId, unit_ids: Collection[UnitId]
) -> dict[UnitId, Decimal]:
    return PostgresUnitRepository(session).coefficients(community_id, unit_ids)


def community_unit_coefficients(
    session: Session, community_id: CommunityId
) -> dict[UnitId, Decimal]:
    """Every unit of the community with its coefficient (a percentage)."""
    return {
        unit.id: unit.coefficient for unit in PostgresUnitRepository(session).list(community_id)
    }


def unit_ids_by_key(
    session: Session, community_id: CommunityId, keys: Collection[tuple[str, str]]
) -> dict[tuple[str, str], UnitId]:
    normalized = {key: (normalize_text(key[0]), normalize_text(key[1])) for key in keys}
    found = PostgresUnitRepository(session).ids_by_key(community_id, set(normalized.values()))
    return {key: found[clean] for key, clean in normalized.items() if clean in found}


def community_rules(session: Session, community_id: CommunityId) -> CommunityRules:
    return PostgresRulesRepository(session).get(community_id)


def lock_unit(session: Session, community_id: CommunityId, unit_id: UnitId) -> bool:
    return PostgresUnitRepository(session).lock(community_id, unit_id)


def unit_labels(
    session: Session, community_id: CommunityId, unit_ids: Collection[UnitId]
) -> dict[UnitId, tuple[str, str]]:
    return PostgresUnitRepository(session).labels(community_id, unit_ids)


def community_unit_labels(
    session: Session, community_id: CommunityId
) -> dict[UnitId, tuple[str, str]]:
    """The `(tower, number)` of every unit of the community, by tower and number."""
    return {
        unit.id: (unit.tower, unit.number)
        for unit in PostgresUnitRepository(session).list(community_id)
    }


def community_exists(session: Session, community_id: CommunityId) -> bool:
    return PostgresCommunityRepository(session).get(community_id) is not None


def community_names(
    session: Session, community_ids: Collection[CommunityId]
) -> dict[CommunityId, str]:
    """The name of each community asked for (the table is global); unknown ids are absent."""
    return PostgresCommunityRepository(session).names(community_ids)


def unit_coefficient_changes(
    session: Session, community_id: CommunityId, unit_id: UnitId
) -> list[CoefficientChange]:
    return PostgresCoefficientChangeRepository(session).for_unit(community_id, unit_id)


def community_ids(session: Session) -> list[CommunityId]:
    return PostgresCommunityRepository(session).ids()


__all__ = [
    "CoefficientChange",
    "CommunityId",
    "CommunityRules",
    "LotteryFrequency",
    "NoticeTooShort",
    "UnitBusy",
    "UnitId",
    "check_notice_period",
    "community_exists",
    "community_ids",
    "community_names",
    "community_rules",
    "community_unit_coefficients",
    "community_unit_labels",
    "earliest_event_at",
    "lock_unit",
    "unit_coefficient_changes",
    "unit_coefficients",
    "unit_ids_by_key",
    "unit_labels",
]
